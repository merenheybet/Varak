from types import SimpleNamespace

from ocrllm.ocr.blocks import Block, sort_into
from ocrllm.positions import word_boxes
from ocrllm.sections import sections


def box(left, top, right, bottom):
    return [[left, top], [right, top], [right, bottom], [left, bottom]]


def line(key, text, left, top, right, kind="table", block=0, height=0.02):
    polygon = box(left, top, right, top + height)
    words = word_boxes(text, text, polygon, "latin", False)
    return {
        "id": key,
        "text": text,
        "polygon": polygon,
        "words": words,
        "direction": "ltr",
        "role": "text",
        "kind": kind,
        "block": block,
    }


def rows_of(section, lines):
    known = {x["id"]: x["text"] for x in lines}
    return [
        [
            (
                cell["column"],
                cell["span"],
                " ".join(known[p["line"]][p["start"] : p["end"]] for p in cell["parts"]),
            )
            for cell in row
        ]
        for row in section["table"]["rows"]
    ]


def table(lean=0.0, slope=0.0):
    lines = [line(0, "Population", 0.42, 0.06, 0.78)]
    for row, texts in enumerate([("Year", "Men", "Women"), *[("1900 ....", "10", "12")] * 9]):
        top = 0.1 + 0.03 * row
        for column, text in enumerate(texts):
            left = 0.1 + 0.3 * column + lean * top
            y = top + slope * left
            lines.append(line(len(lines), text, left, y, left + 0.2))
    return lines


def test_table_with_a_heading_over_two_columns():
    lines = table()
    [section] = sections(lines, 0.7)
    rows = rows_of(section, lines)
    assert rows[0] == [(1, 2, "Population")]
    assert rows[1] == [(0, 1, "Year"), (1, 1, "Men"), (2, 1, "Women")]
    assert rows[2] == [(0, 1, "1900"), (1, 1, "10"), (2, 1, "12")]
    assert section["table"]["heads"] == 2 and section["table"]["columns"] == 3


def test_leaning_and_sloping_tables_keep_their_rows():
    lines = table(lean=0.03, slope=0.015)
    [section] = sections(lines, 0.7)
    rows = rows_of(section, lines)
    assert len(rows) == 11 and all(len(row) == 3 for row in rows[1:])


def test_sections_follow_the_blocks_and_old_pages_have_one():
    lines = [
        line(1, "Heading", 0.1, 0.1, 0.4, "heading", 0),
        line(2, "Some text", 0.1, 0.2, 0.9, "text", 1),
        line(3, "goes on", 0.1, 0.225, 0.5, "text", 1),
    ]
    assert [(x["kind"], x["paragraphs"]) for x in sections(lines, 0.7)] == [
        ("heading", [[1]]),
        ("text", [[2, 3]]),
    ]
    for x in lines:
        x["block"] = x["kind"] = None
    assert [x["kind"] for x in sections(lines, 0.7)] == ["text"]


def test_lines_follow_the_order_of_the_blocks():
    def found(name, *corners):
        return SimpleNamespace(text=name, polygon=box(*corners))

    lines = [
        found("left 1", 0.1, 0.10, 0.45, 0.12),
        found("right 1", 0.55, 0.10, 0.9, 0.12),
        found("left 2", 0.1, 0.13, 0.45, 0.15),
        found("right 2", 0.55, 0.13, 0.9, 0.15),
        found("end", 0.1, 0.9, 0.3, 0.92),
    ]
    blocks = [
        Block("text", (0.08, 0.08, 0.47, 0.17)),
        Block("text", (0.53, 0.08, 0.92, 0.17)),
    ]
    groups = sort_into(blocks, lines, 0.7, "latin")
    names = [[x.text for x in own] for _, own in groups]
    assert names == [["left 1", "left 2"], ["right 1", "right 2"], ["end"]]
