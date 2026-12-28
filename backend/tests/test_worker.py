from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from ocrllm.worker import OcrProcess, Task, choose_engine


def test_engine_choice_follows_the_comparison():
    assert choose_engine("ar", False) == "nuqta-placed"
    assert choose_engine("de", True) == choose_engine("auto", True) == "accurate"
    assert choose_engine("ar", True) == "nuqta-placed"
    assert choose_engine("auto", False) == "mixed"
    assert choose_engine("de", False) == "ppocr5"
    assert choose_engine("tr", False) == "ppocr6"


def test_real_ocr_in_its_own_process(tmp_path):
    image = Image.new("RGB", (900, 300), "white")
    font = ImageFont.load_default(size=48)
    ImageDraw.Draw(image).text((60, 100), "Invoice 12.05.2024", font=font, fill="black")
    image.save(tmp_path / "a.png")
    process = OcrProcess(idle_seconds=60)
    try:
        [line] = process.read(Task(tmp_path / "a.png", 1, "en", "ppocr5"))["lines"]
        assert line["text"] == "Invoice 12.05.2024" and line["direction"] == "ltr"
        with pytest.raises(RuntimeError, match="FileNotFoundError"):
            process.read(Task(Path("/missing.png"), 1, "en", "ppocr5"))
        assert process.read(Task(tmp_path / "a.png", 1, "en", "ppocr5"))
    finally:
        process.close()
    assert process._process is None
