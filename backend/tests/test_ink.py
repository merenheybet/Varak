from PIL import Image, ImageDraw

from ocrllm.ocr.ink import ink_box, ink_of, word_marks
from ocrllm.positions import word_boxes

# Three words with uneven gaps, and an ornament before the first.
WORDS = [(260, 360), (380, 420), (600, 760)]


def page():
    image = Image.new("RGB", (1000, 200), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((110, 60, 140, 100), fill="black")
    for left, right in WORDS:
        for x in range(left, right, 20):
            draw.rectangle((x, 60, x + 16, 100), fill="black")
    return image


BOX = [[0.1, 0.25], [0.8, 0.25], [0.8, 0.55], [0.1, 0.55]]


def test_borders_move_into_the_gaps_and_skip_ornaments():
    text = "abcde fg hkhkhkhk"
    marks = word_marks(ink_of(page()), BOX, text, "latin", False, 0.33)
    places = [(100 + a * 700, 100 + b * 700) for a, b in marks]
    for (left, right), (start, end) in zip(places, WORDS, strict=True):
        assert abs(left - start) < 12 and abs(right - end) < 12


def test_marks_reach_the_word_boxes_and_survive_an_edit():
    text = "abcde fg hkhkhkhk"
    marks = word_marks(ink_of(page()), BOX, text, "latin", False, 0.33)
    found = word_boxes("abcde new fg hkhkhkhk", text, BOX, "latin", False, marks)
    last = [p[0] * 1000 for p in found[-1]["polygon"]]
    assert abs(min(last) - 600) < 15 and abs(max(last) - 760) < 15


def test_free_ink_gets_a_box():
    box = ink_box(ink_of(page()), 0.1, 0.9, 0, 1)
    assert abs(box[0][1] * 200 - 60) < 3 and abs(box[2][0] * 1000 - 760) < 8
    assert ink_box(ink_of(page()), 0.7, 1, 0, 1) is None
