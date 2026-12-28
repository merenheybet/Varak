import pytest

from ocrllm.doubt import (
    certainties,
    current_risks,
    differing,
    disagreements,
    level,
    origins,
    page_risks,
    risk_of_two,
)
from ocrllm.ocr.engines import Line, place, share_certainty


def test_words_that_were_read_differently():
    assert disagreements("the modem city", "the modern city", "latin")[1] > 0
    same = disagreements("the modern city", "the modern  city", "latin")
    assert same == [0, 0, 0]
    # Vowel marks are no mistakes.
    assert disagreements("كَتَبَ", "كتب", "arabic") == [0]


def test_a_word_is_as_certain_as_its_weakest_letter():
    likely = [0.9, 0.8, 1.0, 0.3, 1.0]
    assert certainties("ab cde", likely, "latin") == [0.8, 0.3]


def test_objections_count_less_where_the_second_reader_is_bad():
    good = risk_of_two(0.9, True, 0.02) / risk_of_two(0.9, False, 0.02)
    bad = risk_of_two(0.9, True, 0.6) / risk_of_two(0.9, False, 0.6)
    assert good > 3 * bad


def test_words_split_by_the_page_do_not_count_as_different():
    lines = [
        Line("lockte, seinen", other="lockte, seinen Kame-"),
        Line("Kameraden von dem Fnnd", other="raden von dem Fund"),
    ]
    assert differing(lines, "latin") == [[False, False], [False, False, False, True]]


def test_marks_follow_the_doubtful_words():
    lines = [
        Line("the modem city", certain=(1.0,) * 3 + (0.7,) * 5 + (1.0,) * 4, other="the modern city"),
        Line("is large and old", certain=(1.0,) * 13, other="is large and old"),
        Line("unknown"),
    ]
    first, second, third = page_risks(lines, "latin")
    assert level(first[1]) >= 1 and level(first[0]) == level(max(second)) == 0
    assert third is None


def test_corrected_words_lose_their_mark():
    risks = [0.0, 0.9, 0.5]
    now = current_risks("the modern city", "the modem city", risks, "latin")
    assert now == [0.0, 0.0, 0.5]
    assert origins("a the city", "the city", "latin") == [None, 0, 1]
    assert current_risks("one two", "one two", None, "latin") == [0.0, 0.0]


def test_certainty_follows_letters_to_their_lines():
    lines = share_certainty([Line("ab"), Line("c d")], [0.1, 0.2, 0.3, 0.4])
    assert [line.certain for line in lines] == [(0.1, 0.2), (0.3, 0.4)]
    # If letters were lost on the way, nothing is better than something wrong.
    assert share_certainty([Line("ab")], [0.1])[0].certain is None


@pytest.mark.parametrize(("risk", "expected"), [(0.05, 0), (0.1, 1), (0.3, 2), (1, 3)])
def test_levels(risk, expected):
    assert level(risk) == expected


def test_a_line_that_the_model_skipped_is_kept_and_marked():
    def box(top):
        return [[0.1, top], [0.9, top], [0.9, top + 0.05], [0.1, top + 0.05]]

    rows = ["the first line of the page", "then a second one", "and at last the third"]
    found = [Line(x, box(0.1 + i * 0.1), 0.95) for i, x in enumerate(rows)]
    text = f"{rows[0]}\n{rows[2]}"
    lines = place(found, text, "latin", 0.7)
    letters = [1.0] * len("".join(text.split()))
    lines = share_certainty(lines, letters)
    assert [line.text for line in lines] == rows
    risks = page_risks(lines, "latin")
    assert min(level(x) for x in risks[1]) == 3
    assert max(level(x) for x in risks[0] + risks[2]) == 0
