from ocrllm.paragraphs import group, joins_next, keeps_hyphen
from ocrllm.search import as_place, find, find_in, replacements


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


def test_hyphens_of_compounds_stay():
    text = "a well-developed idea, an example"

    def occurs(word):
        return word in text

    assert keeps_hyphen("the well-", "developed one", occurs)
    assert keeps_hyphen("a self-", "made man", occurs)
    assert not keeps_hyphen("for ex-", "ample", occurs)
    assert not keeps_hyphen("some para-", "digms", occurs)


def _rows(*texts):
    return [
        {"id": i, "page": 1, "text": t, "edited": False} for i, t in enumerate(texts)
    ]


def test_words_and_phrases_across_lines_are_found_and_replaced():
    lines = _rows("wrote Cal-", "lough in New", "York. Callough left")
    found = find_in(lines, "Callough")
    assert [(m["line"], m["exact"], bool(m["rest"])) for m in found] == [
        (0, True, True),
        (2, True, False),
    ]
    places = [as_place(m) for m in found]
    texts = replacements(places, "Gallough", lambda i: lines[i]["text"])
    assert [new for _, new in texts.values()] == [
        "wrote Gallough",
        "in New",
        "York. Gallough left",
    ]
    [phrase] = find_in(lines, "New York")
    texts = replacements([as_place(phrase)], "Old York", lambda i: lines[i]["text"])
    assert texts[1][1] == "lough in Old York" and texts[2][1] == ". Callough left"


def test_part_of_a_split_word_is_uncertain():
    [match] = find_in(_rows("die Camping-", "plätze sind"), "Campingp")
    assert match["rest"] and not match["exact"]
    assert not find_in(_rows("one", "two"), "onetwo")
