from ocrllm.ocr.align import align
from ocrllm.ocr.engines import Line, place


def row(text, number, right=0.9):
    top = number / 10
    return Line(
        text, [[0.1, top], [right, top], [right, top + 0.05], [0.1, top + 0.05]]
    )


def test_splits_accurate_text_using_rough_lines():
    lines = [row("a modem cty wlth", 0), row("o1d walls and", 1), row("a harb0ur", 2, 0.5)]
    text = "a modern city with old walls and a harbour"
    assert align(lines, text, "latin", 0.7)[0] == [
        "a modern city with",
        "old walls and",
        "a harbour",
    ]


def test_line_size_helps_when_words_are_missing():
    lines = [row("one three", 0), row("five seven", 1)]
    text = "one two three four five six seven eight"
    assert align(lines, text, "latin", 0.7)[0] == [
        "one two three four",
        "five six seven eight",
    ]


def test_every_word_is_kept_and_lines_without_text_stay_empty():
    lines = [row("first line here", 0), row("", 1, 0.12), row("second line", 2)]
    parts, loose = align(lines, "first line here\nsecond line", "latin", 0.7)
    assert parts == ["first line here", "", "second line"] and not loose


def test_japanese_is_split_by_character():
    lines = [row("日本语の", 0), row("文章", 1, 0.5)]
    assert align(lines, "日本語の文章", "japanese", 0.7)[0] == ["日本語の", "文章"]


def test_empty_input():
    assert align([], "text", "latin", 1) == ([], [(0, "text")])
    assert align([row("a", 0)], "", "latin", 1) == ([""], [])


def test_place_reports_agreement():
    lines = [row("a modern city", 0), row("xxxxx", 1)]
    placed = place(lines, "a modern city\nold walls", "latin", 0.7)
    assert [x.text for x in placed] == ["a modern city", "old walls"]
    assert placed[0].confidence == 1 and placed[1].confidence < 0.3
    assert placed[0].polygon == lines[0].polygon


def test_text_without_a_line_is_kept_apart():
    lines = [row("chapter one", 2, 0.5), row("it was a dark night", 3)]
    text = "In the name of the king\nchapter one\nit was a dark night"
    parts, loose = align(lines, text, "latin", 0.7, {0: row("", 0).polygon})
    assert parts == ["chapter one", "it was a dark night"]
    assert loose == [(0, "In the name of the king")]
    # Without free ink on the page, no text may go missing from the lines.
    parts, loose = align(lines, text, "latin", 0.7)
    assert not loose and " ".join(parts).split() == text.split()


def test_entry_numbers_go_with_their_entry():
    lines = [row("end of the entry", 0), row("(Name) next entry", 1)]
    placed = place(lines, "end of the entry. 4 (Name) next entry", "latin", 0.7)
    assert [x.text for x in placed] == ["end of the entry.", "4 (Name) next entry"]
