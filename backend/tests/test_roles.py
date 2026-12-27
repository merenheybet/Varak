from ocrllm.roles import mark, offset, printed_number


def row(text, top, left=0.1, right=0.9):
    box = [[left, top], [right, top], [right, top + 0.02], [left, top + 0.02]]
    return {"original": text, "text": text, "polygon": box}


BODY = [row(f"line {n} of the text", 0.2 + n / 30) for n in range(5)]


def roles(lines):
    return [x["role"] for x in mark(lines)]


def test_numbers_of_any_script_and_decoration():
    assert printed_number("٥") == 5 and printed_number("— 15 —") == 15
    assert printed_number("[12]") == 12 and printed_number("S. 5") is None
    assert printed_number("1897 war") is None and printed_number("12345") is None


def test_number_alone_at_the_top_or_bottom():
    assert roles([row("٥", 0.05), *BODY]) == ["page_number"] + ["text"] * 5
    assert roles([*BODY, row("37", 0.9)])[-1] == "page_number"


def test_only_one_number_per_page():
    assert roles([row("5", 0.05), *BODY, row("7", 0.9)]).count("page_number") == 1


def test_numbers_inside_the_text_stay_text():
    assert "page_number" not in roles([*BODY[:2], row("1897", 0.25), *BODY[3:]])
    # The number of a chapter, and the first rows of a table.
    chapter = [row("5", 0.05, 0.1, 0.12), row("Title", 0.05, 0.14, 0.5), *BODY]
    assert "page_number" not in roles(chapter)
    table = [row(str(n), 0.05, n / 10, n / 10 + 0.02) for n in range(1, 5)]
    assert "page_number" not in roles([*table, *BODY])
    assert "page_number" not in roles([row("5", 0.05), row("6", 0.1)])


def test_number_beside_a_running_title():
    for left, right in ((0.1, 0.12), (0.88, 0.9)):
        title = row("BEGINNER'S GREEK BOOK", 0.05, 0.3, 0.7)
        assert roles([row("6", 0.05, left, right), title, *BODY])[0] == "page_number"


def test_offset_needs_agreement():
    assert offset({1: 5, 2: 6, 3: 7, 4: 99}) == 4
    assert offset({1: 5, 2: 6}) is None
    assert offset({1: 5, 2: 9, 3: 1, 4: 40}) is None
