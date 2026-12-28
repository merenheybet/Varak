"""Turns the corrected text into files: plain text, Markdown and Word."""

import io
import re
import zipfile
from dataclasses import dataclass
from xml.sax.saxutils import escape

from ocrllm.ocr.scripts import script_of
from ocrllm.paragraphs import joins_next

_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


@dataclass
class Passage:
    text: str
    rtl: bool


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


def sheet(page: dict, by_line: bool) -> Sheet:
    """page is what the API returns for one page."""
    lines = {line["id"]: line for line in page["lines"]}
    groups = [[lines[key] for key in ids] for ids in page["paragraphs"]]
    if by_line:
        groups = [[line] for group in groups for line in group]
    printed = next(
        (x["text"].strip() for x in page["lines"] if x["role"] == "page_number"), None
    )
    passages = [
        Passage(_CONTROL.sub("", _joined(group)), group[0]["direction"] == "rtl")
        for group in groups
    ]
    return Sheet(page["number"], printed, [x for x in passages if x.text.strip()])


def running(sheets: list[Sheet]) -> list[Passage]:
    """All passages without page breaks. Words split between two pages are joined."""
    result: list[Passage] = []
    for item in sheets:
        for index, passage in enumerate(item.passages):
            before = result[-1] if result else None
            if index == 0 and before and joins_next(before.text, passage.text):
                before.text = before.text[:-1] + passage.text
            else:
                result.append(Passage(passage.text, passage.rtl))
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
    return re.sub(r"^(\s*\d+)([.)])", r"\1\\\2", text)


def markdown(sheets: list[Sheet], breaks: bool, by_line: bool) -> str:
    # Two spaces at the end of a line keep the line break.
    gap = "  \n" if by_line else "\n\n"
    if not breaks:
        return gap.join(_quiet(x.text) for x in running(sheets)) + "\n"
    parts = [
        f"## {x.title}\n\n{gap.join(_quiet(p.text) for p in x.passages)}"
        for x in sheets
    ]
    return "\n\n".join(parts) + "\n"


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
<w:name w:val="Normal"/></w:style></w:styles>"""


def _paragraph(passage: Passage, new_page: bool) -> str:
    first = "<w:pageBreakBefore/>" if new_page else ""
    side = "<w:bidi/>" if passage.rtl else ""
    look = "<w:rPr><w:rtl/></w:rPr>" if passage.rtl else ""
    text = f'<w:t xml:space="preserve">{escape(passage.text)}</w:t>'
    return f"<w:p><w:pPr>{first}{side}</w:pPr><w:r>{look}{text}</w:r></w:p>"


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
