import io
import zipfile
from xml.etree import ElementTree

import pypdfium2
import pytest
from PIL import Image
from pypdf import PdfReader

from ocrllm import export
from ocrllm.positions import word_boxes
from ocrllm.searchable import searchable


def line(key, text, top=0.1, direction="ltr", joins=False, keeps=False, role="text"):
    polygon = [[0.1, top], [0.9, top], [0.9, top + 0.04], [0.1, top + 0.04]]
    script = "arabic" if direction == "rtl" else "latin"
    return {
        "id": key,
        "text": text,
        "direction": direction,
        "role": role,
        "joins_next": joins,
        "keeps_hyphen": keeps,
        "polygon": polygon,
        "words": word_boxes(text, text, polygon, script, direction == "vertical"),
    }


def page(number, lines, paragraphs):
    sections = [{"kind": "text", "paragraphs": paragraphs, "table": None}]
    return {"number": number, "lines": lines, "sections": sections}


@pytest.fixture
def sheets():
    first = page(
        1,
        [
            line(1, "7", role="page_number"),
            line(2, "A well-", joins=True, keeps=True),
            line(3, "made para-", joins=True),
            line(4, "graph & <more>"),
            line(5, "كان مولده", direction="rtl"),
            line(6, "The end of a sen-"),
        ],
        [[2, 3, 4], [5], [6]],
    )
    second = page(2, [line(7, "tence. 東京は"), line(8, "首都")], [[7, 8]])
    return [export.sheet(x, by_line=False) for x in (first, second)]


def test_paragraphs_are_joined_as_in_the_app(sheets):
    assert [x.text for x in sheets[0].passages] == [
        "A well-made paragraph & <more>",
        "كان مولده",
        "The end of a sen-",
    ]
    assert sheets[1].passages[0].text == "tence. 東京は首都"


def test_plain_text_with_and_without_pages(sheets):
    apart = export.plain(sheets, breaks=True, by_line=False)
    assert apart.startswith("[Page 1 (printed: 7)]\n\nA well-made") and "[Page 2]" in apart
    assert "The end of a sentence. 東京は首都" in export.plain(sheets, False, False)
    # Exporting twice gives the same text.
    assert export.plain(sheets, breaks=True, by_line=False) == apart


def test_markdown_shows_the_text_as_it_is():
    text = "1. *no* list #1"
    sheet = export.Sheet(1, None, [export.Passage(text, False)])
    assert "1\\. \\*no\\* list #1" in export.markdown([sheet], True, False)


def test_word_file(sheets):
    data = export.word(sheets, breaks=True, by_line=False)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        document = archive.read("word/document.xml").decode()
    assert "paragraph &amp; &lt;more&gt;" in document
    assert document.count("<w:pageBreakBefore/>") == 1 and document.count("<w:bidi/>") == 1


def found_in(data, number=0):
    with pypdfium2.PdfDocument(data) as pdf:
        return pdf[number].get_textpage().get_text_range()


ARABIC = "ذكره في كتابه (al-Daw) سنة 1490"


def test_searchable_pdf_of_a_picture(tmp_path):
    Image.new("RGB", (800, 1000), "white").save(tmp_path / "a.png")
    lines = [line(1, "The well-made page"), line(2, ARABIC, 0.3, "rtl")]
    data = searchable(tmp_path / "a.png", [{"number": 1, "angle": 0}], lambda n: lines)
    text = found_in(data)
    assert "The well-made page" in text and "كتابه" in text
    assert "al-Daw" in text and "1490" in text


@pytest.mark.parametrize("angle", [0, 90, 180, 270, 357])
def test_turned_pdf_pages_are_put_upright(tmp_path, angle):
    Image.new("RGB", (800, 1000), "white").save(tmp_path / "a.pdf", resolution=100)
    page = {"number": 1, "angle": angle}
    data = searchable(tmp_path / "a.pdf", [page], lambda n: [line(1, "Some words")])
    [result] = PdfReader(io.BytesIO(data)).pages
    wide = float(result.mediabox.width) > float(result.mediabox.height)
    assert wide == (angle in (90, 270))
    with pypdfium2.PdfDocument(data) as pdf:
        text = pdf[0].get_textpage()
        assert "Some words" in text.get_text_range()
        left, bottom, _, top = text.get_charbox(0)
        # Near the top left, wherever the page was turned from.
        assert left < 0.2 * pdf[0].get_width() and bottom > 0.8 * pdf[0].get_height()


def test_an_old_hidden_layer_is_replaced_and_unread_pages_stay(tmp_path):
    Image.new("RGB", (800, 1000), "white").save(tmp_path / "a.png")
    one = [{"number": 1, "angle": 0}]
    old = searchable(tmp_path / "a.png", one, lambda n: [line(1, "wrnog text")])
    (tmp_path / "old.pdf").write_bytes(old)
    new = searchable(tmp_path / "old.pdf", one, lambda n: [line(1, "right text")])
    assert "right text" in found_in(new) and "wrnog" not in found_in(new)
    assert "wrnog" in found_in(searchable(tmp_path / "old.pdf", one, lambda n: []))


@pytest.fixture
def report():
    lines = [
        line(1, "Annual Report", 0.02),
        line(2, "Results", 0.1),
        line(3, "Year      1901", 0.2),
        line(4, "Sales | 5", 0.3),
        line(5, "Fig. 1", 0.4),
    ]

    def part(key, start, end):
        return {"line": key, "start": start, "end": end}

    table = {
        "columns": 3,
        "heads": 1,
        "rows": [
            [
                {"column": 0, "span": 1, "parts": [part(3, 0, 4)]},
                {"column": 1, "span": 2, "parts": [part(3, 10, 14)]},
            ],
            [
                {"column": 0, "span": 1, "parts": [part(4, 0, 7)]},
                {"column": 2, "span": 1, "parts": [part(4, 8, 9)]},
            ],
        ],
    }
    sections = [
        {"kind": "header", "paragraphs": [[1]], "table": None},
        {"kind": "heading", "paragraphs": [[2]], "table": None},
        {"kind": "table", "paragraphs": [], "table": table},
        {"kind": "caption", "paragraphs": [[5]], "table": None},
    ]
    return {"number": 1, "lines": lines, "sections": sections}


def test_headings_and_tables(report):
    sheets = [export.sheet(report, by_line=False)]
    assert export.markdown(sheets, False, False) == (
        "## Results\n\n| Year | 1901 |  |\n| --- | --- | --- |\n"
        "| Sales \\| |  | 5 |\n\n*Fig. 1*\n"
    )
    assert "Year\t1901\t\nSales |\t\t5" in export.plain(sheets, False, False)
    assert "Annual Report" in export.plain([export.sheet(report, False, True)], True, False)

    data = export.word(sheets, breaks=True, by_line=False)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        document = ElementTree.fromstring(archive.read("word/document.xml"))
    name = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    assert [x.get(f"{name}val") for x in document.iter(f"{name}pStyle")] == [
        "Heading1",
        "Caption",
    ]
    # Every row has to fill the same number of columns.
    for row in document.iter(f"{name}tr"):
        spans = [x.find(f"{name}tcPr/{name}gridSpan") for x in row.iter(f"{name}tc")]
        assert sum(1 if x is None else int(x.get(f"{name}val")) for x in spans) == 3


def marked(text, start, end, color="green", note="", **more):
    item = {"start": start, "end": end, "color": color, "note": note, "source": "user"}
    return line(text=text, **more) | {"highlights": [item]}


def test_highlights_and_notes_reach_word():
    lines = [
        marked("plain green goes", 6, 16, key=1),
        marked("on here. Why?", 0, 7, key=2),
        marked("Noted", 0, 5, "pink", "ask <her>\nlater", key=3),
    ]
    sheet = export.sheet(page(1, lines, [[1, 2], [3]]), by_line=False)
    # A stroke over two lines is one highlight.
    [mark] = sheet.passages[0].marks
    assert sheet.passages[0].text[mark.start : mark.end] == "green goes on here"
    with zipfile.ZipFile(io.BytesIO(export.word([sheet], True, False))) as archive:
        document = archive.read("word/document.xml").decode()
        comments = ElementTree.fromstring(archive.read("word/comments.xml"))
        for name in archive.namelist():
            ElementTree.fromstring(archive.read(name))
    assert document.count("<w:shd ") == 2 and document.count("<w:commentReference ") == 1
    assert "".join(comments.itertext()) == "ask <her>later"
    without = export.sheet(
        export.marked_up(page(1, lines, [[1, 2], [3]]), marks=False, doubts=0), False
    )
    assert not any(x.marks for x in without.passages)


def test_own_highlights_reach_the_pdf(tmp_path):
    Image.new("RGB", (800, 1000), "white").save(tmp_path / "a.png")
    lines = [marked("some green words", 5, 10, note="why", key=1)]
    one = [{"number": 1, "angle": 0}]
    data = searchable(tmp_path / "a.png", one, lambda n: lines)
    [mark] = [x.get_object() for x in PdfReader(io.BytesIO(data)).pages[0]["/Annots"]]
    assert mark["/Subtype"] == "/Highlight" and mark["/Contents"] == "why"
    left, _, right, _ = mark["/Rect"]
    assert 80 < left < right < 230
    data = searchable(
        tmp_path / "a.png",
        one,
        lambda n: export.marked_up(page(1, lines, []), False, 0)["lines"],
    )
    assert "/Annots" not in PdfReader(io.BytesIO(data)).pages[0]


def unsure(line, *words):
    """The line with these words as very doubtful, and the first one less so."""
    for word in line["words"]:
        text = line["text"][word["start"] : word["end"]]
        word["doubt"] = 3 if text in words else 1
    return line


def asked(lines, paragraphs, doubts=1):
    return export.sheet(
        export.marked_up(page(1, lines, paragraphs), True, doubts), by_line=False
    )


def test_doubtful_words_get_a_question_mark():
    lines = [
        unsure(line(1, "The *modem, city was", joins=False), "*modem,"),
        unsure(line(2, "gro-", joins=True), "gro-"),
        unsure(line(3, "wing (fast)."), "wing", "(fast)."),
    ]
    sheet = asked(lines, [[1, 2, 3]])
    assert sheet.passages[0].text == "The *modem, city was growing (fast)."
    shown = "The *modem(?), city was growing(?) (fast(?))."
    assert export.plain([sheet], False, False) == shown + "\n"
    assert "\\*modem(?), city" in export.markdown([sheet], False, False)
    # The setting for many marks also shows words with little doubt.
    assert "The(?)" in export.plain([asked(lines, [[1, 2, 3]], 3)], False, False)
    assert "(?)" not in export.plain([asked(lines, [[1, 2, 3]], 0)], False, False)


def test_the_question_mark_never_stands_inside_a_word():
    halves = [
        unsure(line(1, "seinen Kame-", joins=True), "Kame-"),
        line(2, "raden, und wer-", joins=True),
        unsure(line(3, "den."), "den."),
    ]
    text = export.plain([asked(halves, [[1, 2, 3]])], False, False)
    assert text == "seinen Kameraden(?), und werden(?).\n"
    signs = [unsure(line(1, "كانَ مولدهُ،", direction="rtl"), "مولدهُ،")]
    text = export.plain([asked(signs, [[1]])], False, False)
    assert text == "كانَ مولدهُ(?)،\n"


def test_doubtful_words_are_yellow_in_word_and_tell_from_highlights():
    lines = [unsure(line(1, "The modem city"), "modem")]
    lines[0]["highlights"] = [
        {"start": 0, "end": 9, "color": "yellow", "note": "", "source": "scan"}
    ]
    with zipfile.ZipFile(io.BytesIO(export.word([asked(lines, [[1]])], False, False))) as z:
        text = z.read("word/document.xml").decode()
    ElementTree.fromstring(text)
    assert text.count('<w:u w:val="dotted"/>') == 1
    assert '<w:u w:val="dotted"/><w:shd w:val="clear" w:color="auto" w:fill="FFF29A"/>' in text


def test_doubtful_words_in_tables():
    lines = [unsure(line(1, "Coal 1,234"), "1,234"), line(2, "Iron 5")]
    cells = lambda key, a, b: {"line": key, "start": a, "end": b}
    rows = [
        [
            {"column": 0, "span": 1, "parts": [cells(1, 0, 4)]},
            {"column": 1, "span": 1, "parts": [cells(1, 5, 10)]},
        ],
        [
            {"column": 0, "span": 1, "parts": [cells(2, 0, 4)]},
            {"column": 1, "span": 1, "parts": [cells(2, 5, 6)]},
        ],
    ]
    table = {"columns": 2, "heads": 0, "rows": rows}
    content = page(1, lines, []) | {
        "sections": [{"kind": "table", "paragraphs": [], "table": table}]
    }
    sheet = export.sheet(export.marked_up(content, True, 1), False)
    assert export.plain([sheet], False, False) == "Coal\t1,234(?)\nIron\t5\n"
    assert "| Coal | 1,234(?) |" in export.markdown([sheet], False, False)
    data = export.word([sheet], False, False)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = z.read("word/document.xml").decode()
    assert "\ue000" not in text and text.count("dotted") == 1


def test_doubtful_words_are_marked_on_the_scan(tmp_path):
    Image.new("RGB", (400, 600), "white").save(tmp_path / "a.png")
    lines = [unsure(line(1, "The modem city"), "modem")]
    chosen = export.marked_up(page(1, lines, []), True, 1)["lines"]
    one = [{"number": 1, "angle": 0}]
    data = searchable(tmp_path / "a.png", one, lambda n: chosen)
    marks = PdfReader(io.BytesIO(data)).pages[0]["/Annots"]
    assert [x.get_object()["/Subtype"] for x in marks] == ["/Highlight"]
