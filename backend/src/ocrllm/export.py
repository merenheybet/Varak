"""Turns the corrected text into files: plain text, Markdown and Word."""

import io
import re
import zipfile
from dataclasses import dataclass, replace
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


@dataclass
class Passage:
    text: str
    rtl: bool
    kind: str = "text"
    grid: Grid | None = None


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


def _joined(lines: list[dict]) -> str:
    """The lines as running text, with split words put together again."""
    text = ""
    for index, line in enumerate(lines):
        text += line["text"]
        if index + 1 == len(lines):
            break
        if line["joins_next"]:
            text = text if line["keeps_hyphen"] else text[:-1]
        elif script_of(text[-1:]) != "japanese" and text[-1:] not in "。、」":
            text += " "
    return text


def _grid(table: dict, lines: dict[int, dict]) -> Grid:
    def text(cell: dict, head: bool) -> str:
        parts = (lines[x["line"]]["text"][x["start"] : x["end"]] for x in cell["parts"])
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
            text = _CONTROL.sub("", _joined(group))
            passages.append(Passage(text, group[0]["direction"] == "rtl", kind))
    return Sheet(page["number"], printed, [x for x in passages if x.text.strip()])


def running(sheets: list[Sheet]) -> list[Passage]:
    """All passages without page breaks. Words split between two pages are joined."""
    result: list[Passage] = []
    for item in sheets:
        for index, passage in enumerate(item.passages):
            before = result[-1] if result else None
            running_on = index == 0 and before and before.kind == passage.kind == "text"
            if running_on and joins_next(before.text, passage.text):
                before.text = before.text[:-1] + passage.text
            else:
                result.append(replace(passage))
    return result


def plain(sheets: list[Sheet], breaks: bool, by_line: bool) -> str:
    gap = "\n" if by_line else "\n\n"
    if not breaks:
        return gap.join(x.text for x in running(sheets)) + "\n"
    parts = [f"[{x.title}]\n\n{gap.join(p.text for p in x.passages)}" for x in sheets]
    return "\n\n".join(parts) + "\n"


def _quiet(text: str) -> str:
    """Keeps characters of the text from being taken for Markdown."""
    text = re.sub(r"([\\`*_\[\]<>|~])", r"\\\1", text)
    text = re.sub(r"^(\s*)([#+-]|=+$)", r"\1\\\2", text)
    return re.sub(r"^(\s*\d+)([.)])(?=\s|$)", r"\1\\\2", text)


def _marked(passage: Passage) -> str:
    if passage.grid:
        rows = [
            "| " + " | ".join(_quiet(text) for text in row) + " |"
            for row in passage.grid.full_rows()
        ]
        # Markdown tables have exactly one row of headings.
        rows.insert(1, "|" + " --- |" * passage.grid.columns)
        return "\n".join(rows)
    text = _quiet(passage.text)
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
</Types>"""
_LINKS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}" Target="{target}"/>\
</Relationships>"""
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


def _run(text: str, rtl: bool, bold: bool = False) -> str:
    look = ("<w:b/><w:bCs/>" if bold else "") + ("<w:rtl/>" if rtl else "")
    look = f"<w:rPr>{look}</w:rPr>" if look else ""
    return f'<w:r>{look}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _paragraph(passage: Passage, new_page: bool) -> str:
    # Word insists on this order of the settings.
    style = _LOOKS.get(passage.kind)
    settings = f'<w:pStyle w:val="{style}"/>' if style else ""
    settings += "<w:pageBreakBefore/>" if new_page else ""
    settings += "<w:bidi/>" if passage.rtl else ""
    if passage.grid:
        # A table cannot begin a page by itself, but an empty paragraph can.
        first = f"<w:p><w:pPr>{settings}</w:pPr></w:p>" if new_page else ""
        return first + _table(passage.grid, passage.rtl)
    return f"<w:p><w:pPr>{settings}</w:pPr>{_run(passage.text, passage.rtl)}</w:p>"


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
        run = _run(text, rtl, bold) if text else ""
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


def word(sheets: list[Sheet], breaks: bool, by_line: bool) -> bytes:
    if breaks:
        body = [
            _paragraph(passage, new_page=index == 0 and place > 0)
            for place, item in enumerate(x for x in sheets if x.passages)
            for index, passage in enumerate(item.passages)
        ]
    else:
        body = [_paragraph(passage, False) for passage in running(sheets)]
    size = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f"<w:document {_WORD}><w:body>{''.join(body)}{size}</w:body></w:document>"
    )
    parts = {
        "[Content_Types].xml": _TYPES,
        "_rels/.rels": _LINKS.format(kind="officeDocument", target="word/document.xml"),
        "word/_rels/document.xml.rels": _LINKS.format(kind="styles", target="styles.xml"),
        "word/styles.xml": _STYLES,
        "word/document.xml": document,
    }
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return data.getvalue()
