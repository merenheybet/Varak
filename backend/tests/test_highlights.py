import numpy as np
import pytest
from PIL import Image, ImageDraw

from ocrllm.highlights import moved, ranges
from ocrllm.ocr.markers import Markers
from ocrllm.search import Conflict
from ocrllm.store import Missing, Store

BOX = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.2], [0.1, 0.2]]
LOW = [[x, y + 0.3] for x, y in BOX]


def line(text, polygon=BOX, highlights=()):
    return {
        "text": text,
        "polygon": polygon,
        "direction": "ltr",
        "confidence": 0.9,
        "highlights": list(highlights),
    }


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "a.db")
    yield store
    store.close()


def start(store, *lines):
    key = store.add_document("a.pdf", "a", "en", False, [0.7])
    page = store.page(key, 1)["id"]
    store.replace_lines(page, list(lines))
    return key, page


def shown(store, key):
    return [
        (x["text"][x["start"] : x["end"]], x["color"], x["note"])
        for x in store.highlights(key)
    ]


def add(store, key, found, color="green", note="", place=0):
    first = store.document_lines(key)[place]
    begin = first["text"].index(found)
    anchor = {"line": first["id"], "start": begin, "end": begin + len(found)}
    return store.add_highlight(key, anchor | {"found": found}, color, note)


def change(store, key, new, place=0):
    old = store.document_lines(key)[place]
    store.change(key, {old["id"]: (old["text"], new)}, "user", "edit")


def test_highlight_follows_corrections_and_comes_back_on_undo(store):
    key, _ = start(store, line("the modem city wall"))
    add(store, key, "modem city", note="why?")
    change(store, key, "in all of the modern city wall")
    assert shown(store, key) == [("modern city", "green", "why?")]
    change(store, key, "in all of the wall")
    assert shown(store, key) == []
    store.step(key, back=True)
    store.step(key, back=True)
    assert shown(store, key) == [("modem city", "green", "why?")]


def test_own_highlights_survive_reading_again(store):
    key, page = start(store, line("a modem city", highlights=[(0, 1, "yellow")]))
    add(store, key, "modem city", note="keep me")
    # The words are read differently now, and the line moved a little.
    near = [[x, y + 0.02] for x, y in BOX]
    store.replace_lines(page, [line("new", LOW), line("a modern city", near)])
    assert shown(store, key) == [("modern city", "green", "keep me")]
    # Nothing at that place: not shown, but not lost either.
    store.replace_lines(page, [line("other", LOW)])
    assert shown(store, key) == []
    store.replace_lines(page, [line("a modem city")])
    assert shown(store, key) == [("modem city", "green", "keep me")]


def test_marks_of_the_scan_are_replaced_but_not_twice(store):
    marked = line("one two", highlights=[(0, 3, "yellow")])
    key, page = start(store, marked)
    store.replace_lines(page, [marked])
    assert shown(store, key) == [("one", "yellow", "")]
    # Once the user has written a note, it is theirs.
    store.change_highlight(store.highlights(key)[0]["id"], None, "look")
    store.replace_lines(page, [marked])
    assert shown(store, key) == [("one", "yellow", "look")]


def test_a_small_own_highlight_leaves_the_larger_one_of_the_scan(store):
    marked = line("one two three", highlights=[(0, 13, "orange")])
    key, page = start(store, marked)
    add(store, key, "one", "blue")
    store.replace_lines(page, [marked])
    assert sorted(shown(store, key)) == [("one", "blue", ""), ("one two three", "orange", "")]


def test_new_colour_replaces_the_old_one_but_no_notes(store):
    key, _ = start(store, line("one two three"))
    add(store, key, "two")
    add(store, key, "one two", "pink")
    assert shown(store, key) == [("one two", "pink", "")]
    first = add(store, key, "three", "blue", "note")
    add(store, key, "three", "red")
    assert len(shown(store, key)) == 3
    store.delete_highlight(first)
    with pytest.raises(Missing):
        store.delete_highlight(first)
    with pytest.raises(Conflict):
        anchor = {"line": store.document_lines(key)[0]["id"], "start": 0, "end": 3}
        store.add_highlight(key, anchor | {"found": "two"}, "red")


def test_ranges_join_words_of_one_colour():
    colours = ["green", "green", None, "pink"]
    assert ranges("ab cd ef gh", colours, "latin") == [(0, 5, "green"), (9, 11, "pink")]
    assert moved("ab cd", "ab  cd", 3, 5, "cd") == (4, 6)


@pytest.mark.parametrize(
    ("colour", "name"),
    [
        ((255, 242, 60), "yellow"),
        ((250, 205, 135), "orange"),
        ((190, 250, 95), "green"),
        ((255, 150, 200), "pink"),
        ((130, 210, 255), "blue"),
    ],
)
@pytest.mark.parametrize("paper", [(255, 255, 255), (246, 236, 214)])
def test_highlighter_is_told_from_pen_and_paper(colour, name, paper):
    image = Image.new("RGB", (800, 1000), paper)
    draw = ImageDraw.Draw(image)
    draw.rectangle((90, 95, 330, 145), fill=colour)
    for left in (100, 450):
        for x in range(left, left + 200, 14):
            draw.line((x, 105, x + 6, 135), fill=(30, 30, 30), width=3)
    # Writing with a coloured pen.
    for x in range(100, 300, 14):
        draw.line((x, 305, x + 6, 335), fill=(230, 120, 0), width=3)
    markers = Markers(image)

    def place(left, top):
        right, bottom = (left + 210) / 800, (top + 40) / 1000
        return [[left / 800, top / 1000], [right, top / 1000], [right, bottom], [left / 800, bottom]]

    assert markers.any and markers.colour(place(98, 100)) == name
    assert markers.colour(place(448, 100)) is None
    assert markers.colour(place(98, 300)) is None


def test_pages_without_colour_are_skipped():
    noise = np.random.default_rng(1).normal(225, 8, (500, 400, 1)).clip(0, 255)
    assert not Markers(Image.fromarray(noise.astype("uint8").repeat(3, 2))).any
