"""Turns the corrected text into files: plain text, Markdown and Word."""

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field, replace
from xml.sax.saxutils import escape

from ocrllm.ocr.scripts import script_of
from ocrllm.paragraphs import joins_next

_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


# Parts of a page that repeat on every page of a book.
_EDGES = ("header", "footer", "number")


@dataclass
class Grid:
    columns: int
    heads: int
    # For each row, its cells: (column, how many columns it covers, text).
    rows: list[list[tuple[int, int, str]]]

    def full_rows(self) -> list[list[str]]:
        """Every row with all columns, for formats without wide cells."""
        result = []
        for row in self.rows:
            texts = [""] * self.columns
            for column, _, text in row:
                texts[column] = text
            result.append(texts)
        return result


@dataclass(frozen=True)
class Mark:
    """A highlight in a passage."""

    start: int
    end: int
    color: str
    note: str
    # A word that may have been misread, not a highlight.
    doubt: bool = False


@dataclass
class Passage:
    text: str
    rtl: bool
    kind: str = "text"
    grid: Grid | None = None
    marks: list[Mark] = field(default_factory=list)


@dataclass
class Sheet:
    """One page of the document, ready to be written."""

    number: int
    printed: str | None
    passages: list[Passage]

    @property
    def title(self) -> str:
        printed = f" (printed: {self.printed})" if self.printed else ""
        return f"Page {self.number}{printed}"


# Around doubtful words in tables, whose cells are plain text. Never part of a text.
_FROM, _TO = "\ue000", "\ue001"
_AROUND = re.compile(f"[{_FROM}{_TO}]")
_ASK = "(?)"


def _is_letter(char: str) -> bool:
    # Arabic vowel signs belong to the letter before them.
    return char.isalnum() or unicodedata.category(char).startswith("M")


def _whole_words(text: str, marks: list[Mark]) -> list[Mark]:
    """Doubtful halves of words that stood on two lines become doubtful words."""
    result: list[Mark] = []
    for mark in marks:
        start, end = mark.start, mark.end
        if script_of(text[start:end]) != "japanese":
            while start and _is_letter(text[start - 1]):
                start -= 1
            while end < len(text) and _is_letter(text[end]):
                end += 1
        if result and start < result[-1].end:
            result[-1] = replace(result[-1], end=max(end, result[-1].end))
        else:
            result.append(replace(mark, start=start, end=end))
    return result


def _doubtful(line: dict, amount: int) -> list[tuple[int, int]]:
    """Where words stand that may be wrong, without the punctuation around them."""
    result: list[tuple[int, int]] = []
    for word in line["words"]:
        if word.get("doubt", 0) < 4 - amount:
            continue
        text = line["text"][word["start"] : word["end"]]
        letters = [index for index, char in enumerate(text) if _is_letter(char)]
        if not letters:
            continue
        start, end = word["start"] + letters[0], word["start"] + letters[-1] + 1
        if result and result[-1][1] == start:
            # Japanese has no spaces, so its pieces are parts of longer words.
            result[-1] = result[-1][0], end
        else:
            result.append((start, end))
    return result


def marked_up(page: dict, marks: bool, doubts: int) -> dict:
    """The page with the highlights that belong into the file.

    marks keeps highlights and notes. doubts adds the words that may be wrong, from
    0 for none to 3 for many.
    """
    lines = []
    for line in page["lines"]:
        kept = list(line.get("highlights", ())) if marks else []
        if doubts:
            look = {"color": "yellow", "note": "", "source": "user", "doubt": True}
            kept += [
                look | {"start": start, "end": end}
                for start, end in _doubtful(line, doubts)
            ]
        lines.append(line | {"highlights": kept})
    return page | {"lines": lines}


def _joined(lines: list[dict]) -> tuple[str, list[Mark]]:
    """The lines as running text, with split words put together again, and highlights."""
    text = ""
    marks: list[Mark] = []
    doubts: list[Mark] = []
    for index, line in enumerate(lines):
        for item in line.get("highlights", ()):
            start, end = len(text) + item["start"], len(text) + item["end"]
            if item.get("doubt"):
                doubts.append(Mark(start, end, item["color"], "", True))
                continue
            before = marks[-1] if marks else None
            # One stroke of the pen often goes on in the next line.
            if (
                before
                and not (before.note or item["note"])
                and before.color == item["color"]
                and item["start"] == 0
                and before.end >= len(text) - 1
            ):
                marks[-1] = replace(before, end=end)
            else:
                marks.append(Mark(start, end, item["color"], item["note"]))
        text += line["text"]
        if index + 1 == len(lines):
            break
        if line["joins_next"]:
            text = text if line["keeps_hyphen"] else text[:-1]
        elif script_of(text[-1:]) != "japanese" and text[-1:] not in "。、」":
            text += " "
    # Hyphens may be gone from the end of a line.
    marks = [replace(x, end=min(x.end, len(text))) for x in marks]
    return text, marks + _whole_words(text, doubts)


def _grid(table: dict, lines: dict[int, dict]) -> Grid:
    def part(line: dict, start: int, end: int) -> str:
        text = line["text"][start:end]
        for item in sorted(line.get("highlights", ()), key=lambda x: -x["start"]):
            a, b = max(item["start"], start) - start, min(item["end"], end) - start
            if item.get("doubt") and a < b:
                text = f"{text[:a]}{_FROM}{text[a:b]}{_TO}{text[b:]}"
        return text

    def text(cell: dict, head: bool) -> str:
        parts = (part(lines[x["line"]], x["start"], x["end"]) for x in cell["parts"])
        found = _CONTROL.sub("", " ".join(parts))
        # Rows of dots only lead the eye from a label to its number.
        return found if head else re.sub(r"[\s.·…]+$", "", found)

    rows = [
        [
            (cell["column"], cell["span"], text(cell, index < table["heads"]))
            for cell in row
        ]
        for index, row in enumerate(table["rows"])
    ]
    return Grid(table["columns"], table["heads"], rows)


def sheet(page: dict, by_line: bool, edges: bool = False) -> Sheet:
    """page is what the API returns for one page. edges keeps headers and footers."""
    lines = {line["id"]: line for line in page["lines"]}
    printed = next(
        (x["text"].strip() for x in page["lines"] if x["role"] == "page_number"), None
    )
    passages = []
    for section in page["sections"]:
        kind = section["kind"]
        if kind in _EDGES and not edges:
            continue
        if section["table"]:
            grid = _grid(section["table"], lines)
            first = lines[section["table"]["rows"][0][0]["parts"][0]["line"]]
            rtl = first["direction"] == "rtl"
            text = "\n".join("\t".join(row) for row in grid.full_rows())
            passages.append(Passage(text, rtl, kind, grid))
            continue
        groups = [[lines[key] for key in ids] for ids in section["paragraphs"]]
        if by_line and kind not in ("title", "heading"):
            groups = [[line] for group in groups for line in group]
        for group in groups:
            text, marks = _joined(group)
            # Of the same length, or the highlights would move.
            text = _CONTROL.sub(" ", text)
            rtl = group[0]["direction"] == "rtl"
            passages.append(Passage(text, rtl, kind, marks=marks))
    return Sheet(page["number"], printed, [x for x in passages if x.text.strip()])


def running(sheets: list[Sheet]) -> list[Passage]:
    """All passages without page breaks. Words split between two pages are joined."""
    result: list[Passage] = []
    for item in sheets:
        for index, passage in enumerate(item.passages):
            before = result[-1] if result else None
            running_on = index == 0 and before and before.kind == passage.kind == "text"
            if running_on and joins_next(before.text, passage.text):
                cut = len(before.text) - 1
                before.marks = before.marks + [
                    replace(x, start=x.start + cut, end=x.end + cut) for x in passage.marks
                ]
                before.text = before.text[:-1] + passage.text
            else:
                result.append(replace(passage))
    return result


def _asking(passage: Passage) -> str:
    """The text with a question mark after each word that may be wrong."""
    if passage.grid:
        return passage.text.replace(_FROM, "").replace(_TO, _ASK)
    text = passage.text
    for mark in sorted(passage.marks, key=lambda x: -x.end):
        if mark.doubt:
            text = text[: mark.end] + _ASK + text[mark.end :]
    return text


def plain(sheets: list[Sheet], breaks: bool, by_line: bool) -> str:
    gap = "\n" if by_line else "\n\n"
    if not breaks:
        return gap.join(_asking(x) for x in running(sheets)) + "\n"
    parts = [f"[{x.title}]\n\n{gap.join(_asking(p) for p in x.passages)}" for x in sheets]
    return "\n\n".join(parts) + "\n"


def _quiet(text: str) -> str:
    """Keeps characters of the text from being taken for Markdown."""
    text = re.sub(r"([\\`*_\[\]<>|~])", r"\\\1", text)
    text = re.sub(r"^(\s*)([#+-]|=+$)", r"\1\\\2", text)
    return re.sub(r"^(\s*\d+)([.)])(?=\s|$)", r"\1\\\2", text)


def _marked(passage: Passage) -> str:
    if passage.grid:
        rows = [
            "| "
            + " | ".join(
                _quiet(text).replace(_FROM, "").replace(_TO, _ASK) for text in row
            )
            + " |"
            for row in passage.grid.full_rows()
        ]
        # Markdown tables have exactly one row of headings.
        rows.insert(1, "|" + " --- |" * passage.grid.columns)
        return "\n".join(rows)
    text = _quiet(_asking(passage))
    if passage.kind in ("title", "heading"):
        return f"{'#' if passage.kind == 'title' else '##'} {text}"
    return f"*{text}*" if passage.kind == "caption" else text


def markdown(sheets: list[Sheet], breaks: bool, by_line: bool) -> str:
    def write(passages: list[Passage]) -> str:
        text = ""
        for before, passage in zip([None, *passages], passages):
            if before:
                # Two spaces at the end of a line keep the line break.
                close = by_line and before.kind == passage.kind == "text"
                text += "  \n" if close else "\n\n"
            text += _marked(passage)
        return text

    if not breaks:
        return write(running(sheets)) + "\n"
    return "\n\n".join(f"**[{x.title}]**\n\n{write(x.passages)}" for x in sheets) + "\n"


_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\
<Default Extension="xml" ContentType="application/xml"/>\
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>\
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>\
<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>\
</Types>"""
_LINKS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}" Target="{target}"/>\
</Relationships>"""
_COMMENT_LINK = (
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/'
    '2006/relationships/comments" Target="comments.xml"/>'
)
_WORD = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_STYLES = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles {_WORD}><w:docDefaults><w:rPrDefault><w:rPr>\
<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>\
<w:sz w:val="24"/><w:szCs w:val="28"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>\
<w:spacing w:after="160" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>\
</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal">\
<w:name w:val="Normal"/></w:style>\
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>\
<w:pPr><w:spacing w:before="240" w:after="240"/></w:pPr><w:rPr><w:b/><w:bCs/><w:sz w:val="36"/><w:szCs w:val="40"/></w:rPr></w:style>\
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>\
<w:pPr><w:keepNext/><w:spacing w:before="240"/><w:outlineLvl w:val="0"/></w:pPr>\
<w:rPr><w:b/><w:bCs/><w:sz w:val="28"/><w:szCs w:val="32"/></w:rPr></w:style>\
<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/><w:basedOn w:val="Normal"/>\
<w:rPr><w:i/><w:iCs/><w:sz w:val="20"/><w:szCs w:val="24"/></w:rPr></w:style>\
<w:style w:type="paragraph" w:styleId="Small"><w:name w:val="Small text"/><w:basedOn w:val="Normal"/>\
<w:rPr><w:sz w:val="20"/><w:szCs w:val="24"/></w:rPr></w:style></w:styles>"""

_LOOKS = {
    "title": "Title",
    "heading": "Heading1",
    "caption": "Caption",
    "footnote": "Small",
    "aside": "Small",
    "header": "Small",
    "footer": "Small",
}


# Light enough for black text.
_FILLS = {
    "yellow": "FFF29A",
    "orange": "FFD59A",
    "red": "FFB3A8",
    "pink": "FFC4DE",
    "green": "C8F0A8",
    "blue": "B5DDFB",
    "purple": "DCC8F7",
}


def _run(
    text: str,
    rtl: bool,
    bold: bool = False,
    color: str | None = None,
    doubt: bool = False,
) -> str:
    look = "<w:b/><w:bCs/>" if bold else ""
    # Dots under the word tell it from a passage that was highlighted.
    look += '<w:u w:val="dotted"/>' if doubt else ""
    if color:
        look += f'<w:shd w:val="clear" w:color="auto" w:fill="{_FILLS[color]}"/>'
    look += "<w:rtl/>" if rtl else ""
    look = f"<w:rPr>{look}</w:rPr>" if look else ""
    return f'<w:r>{look}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _runs(passage: Passage, notes: list[str]) -> str:
    """The text in pieces, with colours. Notes become comments, added to notes."""
    borders = {0, len(passage.text)}
    for mark in passage.marks:
        borders |= {mark.start, mark.end}
    places = sorted(x for x in borders if 0 <= x <= len(passage.text))
    first = len(notes)
    noted = [mark for mark in passage.marks if mark.note]
    notes += [mark.note for mark in noted]
    result = ""
    for start, end in zip(places, places[1:]):
        for key, mark in enumerate(noted, first):
            if mark.start == start:
                result += f'<w:commentRangeStart w:id="{key}"/>'
        here = [x for x in passage.marks if x.start <= start and end <= x.end]
        color = here[-1].color if here else None
        doubt = any(x.doubt for x in here)
        result += _run(passage.text[start:end], passage.rtl, color=color, doubt=doubt)
        for key, mark in enumerate(noted, first):
            if mark.end == end:
                result += (
                    f'<w:commentRangeEnd w:id="{key}"/>'
                    f'<w:r><w:commentReference w:id="{key}"/></w:r>'
                )
    return result


def _paragraph(passage: Passage, new_page: bool, notes: list[str]) -> str:
    # Word insists on this order of the settings.
    style = _LOOKS.get(passage.kind)
    settings = f'<w:pStyle w:val="{style}"/>' if style else ""
    settings += "<w:pageBreakBefore/>" if new_page else ""
    settings += "<w:bidi/>" if passage.rtl else ""
    if passage.grid:
        # A table cannot begin a page by itself, but an empty paragraph can.
        first = f"<w:p><w:pPr>{settings}</w:pPr></w:p>" if new_page else ""
        return first + _table(passage.grid, passage.rtl)
    return f"<w:p><w:pPr>{settings}</w:pPr>{_runs(passage, notes)}</w:p>"


def _table(grid: Grid, rtl: bool) -> str:
    side = '<w:bidiVisual/>' if rtl else ""
    lines = "".join(
        f'<w:{name} w:val="single" w:sz="4" w:space="0" w:color="A0A0A0"/>'
        for name in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    settings = (
        f'<w:tblPr>{side}<w:tblW w:w="0" w:type="auto"/>'
        f"<w:tblBorders>{lines}</w:tblBorders></w:tblPr>"
        f"<w:tblGrid>{'<w:gridCol/>' * grid.columns}</w:tblGrid>"
    )
    flow = '<w:pPr><w:spacing w:after="0"/></w:pPr>'
    if rtl:
        flow = '<w:pPr><w:bidi/><w:spacing w:after="0"/></w:pPr>'

    def cell(text: str, span: int, bold: bool) -> str:
        wide = f'<w:gridSpan w:val="{span}"/>' if span > 1 else ""
        run = "".join(
            _run(piece, rtl, bold, "yellow" if index % 2 else None, index % 2 == 1)
            for index, piece in enumerate(_AROUND.split(text))
            if piece
        )
        return f"<w:tc><w:tcPr>{wide}</w:tcPr><w:p>{flow}{run}</w:p></w:tc>"

    rows = []
    for index, row in enumerate(grid.rows):
        cells, column = [], 0
        for start, span, text in row:
            cells += [cell("", 1, False)] * (start - column)
            # Never wider than up to the next cell, or Word calls the file damaged.
            limit = min((x for x, _, _ in row if x > start), default=grid.columns)
            span = min(span, limit - start)
            cells.append(cell(text, span, index < grid.heads))
            column = start + span
        cells += [cell("", 1, False)] * (grid.columns - column)
        head = "<w:trPr><w:tblHeader/></w:trPr>" if index < grid.heads else ""
        rows.append(f"<w:tr>{head}{''.join(cells)}</w:tr>")
    # Two tables in a row would melt into one without something between them.
    return f"<w:tbl>{settings}{''.join(rows)}</w:tbl><w:p/>"


def _comments(notes: list[str]) -> str:
    items = "".join(
        f'<w:comment w:id="{key}" w:author="OCRLLM" w:initials="O">'
        + "".join(
            f'<w:p><w:r><w:t xml:space="preserve">{escape(_CONTROL.sub("", row))}</w:t></w:r></w:p>'
            for row in note.splitlines()
        )
        + "</w:comment>"
        for key, note in enumerate(notes)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f"<w:comments {_WORD}>{items}</w:comments>"
    )


def word(sheets: list[Sheet], breaks: bool, by_line: bool) -> bytes:
    notes: list[str] = []
    if breaks:
        body = [
            _paragraph(passage, index == 0 and place > 0, notes)
            for place, item in enumerate(x for x in sheets if x.passages)
            for index, passage in enumerate(item.passages)
        ]
    else:
        body = [_paragraph(passage, False, notes) for passage in running(sheets)]
    size = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f"<w:document {_WORD}><w:body>{''.join(body)}{size}</w:body></w:document>"
    )
    parts = {
        "[Content_Types].xml": _TYPES,
        "_rels/.rels": _LINKS.format(kind="officeDocument", target="word/document.xml"),
        "word/_rels/document.xml.rels": _LINKS.format(kind="styles", target="styles.xml")
        .replace("</Relationships>", _COMMENT_LINK + "</Relationships>"),
        "word/comments.xml": _comments(notes),
        "word/styles.xml": _STYLES,
        "word/document.xml": document,
    }
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return data.getvalue()
