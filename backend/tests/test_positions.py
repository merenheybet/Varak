from ocrllm.positions import word_boxes

BOX = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.2], [0.1, 0.2]]


def spans(text, original=None, script="latin", vertical=False):
    found = word_boxes(text, original or text, BOX, script, vertical)
    axis = 1 if vertical else 0
    return {
        text[w["start"] : w["end"]]: (
            min(p[axis] for p in w["polygon"]),
            max(p[axis] for p in w["polygon"]),
        )
        for w in found
    }


def test_words_fill_the_line_in_order():
    places = spans("one two three")
    assert abs(places["one"][0] - 0.1) < 1e-9 and abs(places["three"][1] - 0.9) < 1e-9
    assert places["one"][1] < places["two"][0] < places["two"][1] < places["three"][0]


def test_arabic_runs_from_right_to_left():
    places = spans("كتاب جديد", script="arabic")
    assert places["كتاب"][0] > places["جديد"][1]


def test_vertical_japanese_runs_down():
    places = spans("日本", script="japanese", vertical=True)
    assert places["日"][1] <= places["本"][0] + 1e-9


def test_added_words_do_not_move_the_others():
    before, after = spans("one two three"), spans("one extra two three", "one two three")
    for word in ("one", "two", "three"):
        assert abs(before[word][0] - after[word][0]) < 0.02


def test_empty_original_still_gives_boxes():
    assert len(word_boxes("new words", "", BOX, "latin", False)) == 2
