from ocrllm.ocr.engines import Line
from ocrllm.ocr.layout import reading_order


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


def columns(first=0.2):
    left = [line(str(n), 0.1, first + n / 20, 0.45, first + n / 20 + 0.03) for n in range(5)]
    right = [line("abcde"[n], 0.55, first + n / 20, 0.9, first + n / 20 + 0.03) for n in range(5)]
    return [x for pair in zip(left, right) for x in pair]


def test_columns_are_read_one_after_the_other():
    title = line("T", 0.1, 0.1, 0.9, 0.15)
    footer = line("F", 0.1, 0.6, 0.9, 0.65)
    assert order([footer, *columns(), title]) == "T01234abcdeF"
    assert order([footer, *columns(), title], "arabic") == "Tabcde01234F"


def test_a_few_items_side_by_side_stay_in_rows():
    assert order(columns()[:6]) == "0a1b2c"


def test_two_pairs_of_columns_at_different_positions():
    poem = [line("wxyz"[n], 0.3, n / 20, 0.5, n / 20 + 0.03) for n in range(4)]
    poem += [line("WXYZ"[n], 0.6, n / 20, 0.8, n / 20 + 0.03) for n in range(4)]
    heading = line("-", 0.3, 0.3, 0.7, 0.33)
    assert order([*columns(0.4), heading, *poem]) == "wxyzWXYZ-01234abcde"
