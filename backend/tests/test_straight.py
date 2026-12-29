import pytest
from PIL import Image, ImageDraw, ImageFont

from ocrllm.ocr import straight
from ocrllm.ocr.engines import PaddleEngine
from ocrllm.ocr.straight import find_angle, turn

ROWS = [
    "The committee met again on Tuesday morning to discuss",
    "the plans for the new library, which had been delayed",
    "by a shortage of building materials since the spring.",
    "Several members asked whether the opening could still",
    "take place before the end of the year, as promised.",
]


@pytest.fixture(scope="module")
def engine():
    engine = PaddleEngine(5)
    yield engine
    engine.close()


@pytest.fixture(scope="module")
def page():
    image = Image.new("RGB", (1500, 1000), "white")
    font = ImageFont.load_default(size=44)
    for index, row in enumerate(ROWS):
        place = (120, 150 + index * 110)
        ImageDraw.Draw(image).text(place, row, font=font, fill="black")
    return image


@pytest.mark.parametrize("turned", [0, 90, 180, 270])
@pytest.mark.parametrize("script", ["latin", "mixed"])
def test_turned_pages_are_put_upright(engine, page, turned, script):
    scan = page.rotate(turned, expand=True)
    angle = find_angle(scan, engine.loaded, script)
    assert (angle + turned) % 360 == 0
    assert turn(scan, angle).size == page.size


def test_crooked_page_is_levelled(engine, page):
    scan = page.rotate(-4, expand=True, fillcolor="white")
    angle = find_angle(scan, engine.loaded, "latin")
    assert angle == pytest.approx(4, abs=0.4)
    lines = engine.read(turn(scan, angle), "latin")
    assert [line.text for line in lines] == ROWS


def test_page_without_text_is_left_alone(engine):
    blank = Image.new("RGB", (800, 1000), "white")
    assert find_angle(blank, engine.loaded, "mixed") == 0
    assert turn(blank, 0) is blank


def test_decorated_titles_are_not_flipped_on_weak_evidence(engine, page, monkeypatch):
    def readings(upright, flipped):
        monkeypatch.setattr(
            straight, "_both_ways", lambda strip, engine: [("a", upright), ("a", flipped)]
        )
        return find_angle(page, engine.loaded, "latin")

    # Slightly surer upside down, but hardly readable either way.
    assert readings(0.2, 0.4) == 0
    assert readings(0.4, 0.8) == 180
