from ocrllm.paragraphs import group, joins_next
from ocrllm.search import find


def test_find_separates_exact_from_uncertain():
    found = find("Camping, camping und Campingplatz", "Camping")
    assert [(m.start, m.exact) for m in found] == [(0, True), (9, False), (21, False)]


def test_find_takes_symbols_literally():
    assert len(find("a.b axb", "a.b")) == 1
    assert find("abc", " ") == []


def row(key, top, left=0.1, right=0.9):
    return {
        "id": key,
        "direction": "ltr",
        "polygon": [[left, top], [right, top], [right, top + 0.02], [left, top + 0.02]],
    }


def test_paragraphs_break_at_gaps_indents_and_short_lines():
    lines = [row(1, 0.1), row(2, 0.125), row(3, 0.2), row(4, 0.225, right=0.4)]
    lines += [row(5, 0.25), row(6, 0.275, left=0.14)]
    assert group(lines) == [[1, 2], [3, 4], [5], [6]]
    assert group([]) == []


def test_only_word_splitting_hyphens_join():
    assert joins_next("para-", "digms of")
    assert not joins_next("1900-", "bis") and not joins_next("Nord-", "Süd")
