from ocrbench.engines import Line
from ocrbench.layout import reading_order


def line(text, left, top, right, bottom):
    return Line(text, [[left, top], [right, top], [right, bottom], [left, bottom]])


def order(lines, script="latin", aspect=1.0):
    return "".join(x.text for x in reading_order(lines, aspect, script))


def test_uneven_boxes_in_one_row_read_left_to_right():
    lines = [line("b", 0.5, 0.10, 0.9, 0.15), line("a", 0.1, 0.11, 0.4, 0.16)]
    assert order([*lines, line("c", 0.1, 0.2, 0.9, 0.25)]) == "abc"


def test_arabic_rows_read_right_to_left():
    lines = [line("b", 0.1, 0.1, 0.4, 0.15), line("a", 0.5, 0.1, 0.9, 0.15)]
    assert order(lines, "arabic") == "ab"


def test_vertical_japanese_reads_columns_from_the_right():
    lines = [
        line("c", 0.1, 0.1, 0.15, 0.9),
        line("b", 0.8, 0.6, 0.85, 0.9),
        line("a", 0.8, 0.1, 0.85, 0.5),
    ]
    assert order(lines, "japanese") == "abc"


def test_horizontal_japanese_reads_rows():
    lines = [line("b", 0.1, 0.3, 0.9, 0.35), line("a", 0.1, 0.1, 0.9, 0.15)]
    assert order(lines, "japanese") == "ab"
