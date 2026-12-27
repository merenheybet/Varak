import base64
import io

from PIL import Image, ImageDraw, ImageFont

from ocrllm.ocr.engines import PaddleEngine, crop
from ocrllm.ocr.llama import chat_payload


def test_payload_puts_image_before_prompt_and_adds_schema():
    payload = chat_payload("read", Image.new("RGB", (4, 3)), {"type": "object"})
    image, text = payload["messages"][0]["content"]
    data = image["image_url"]["url"].removeprefix("data:image/png;base64,")
    assert Image.open(io.BytesIO(base64.b64decode(data))).size == (4, 3)
    assert text == {"type": "text", "text": "read"}
    assert payload["response_format"]["json_schema"]["schema"] == {"type": "object"}


def test_crop_adds_padding_and_stays_inside_page():
    page = Image.new("RGB", (100, 100))
    middle = [[0.2, 0.4], [0.8, 0.4], [0.8, 0.6], [0.2, 0.6]]
    corner = [[0, 0], [1, 0], [1, 0.2], [0, 0.2]]
    assert crop(page, middle).size == (66, 26)
    assert crop(page, corner).size == (100, 23)


def test_ppocr6_skips_scripts_it_cannot_read():
    assert not PaddleEngine(6).supports("arabic")
    assert PaddleEngine(5).supports("arabic")


def test_ppocr_reads_printed_line_with_position():
    image = Image.new("RGB", (900, 300), "white")
    font = ImageFont.load_default(size=48)
    ImageDraw.Draw(image).text((60, 100), "Invoice 12.05.2024", font=font, fill="black")
    [line] = PaddleEngine(5).read(image, "latin")
    assert line.text == "Invoice 12.05.2024"
    assert line.confidence > 0.9
    assert all(0 <= value <= 1 for point in line.polygon for value in point)


def test_llama_server_uses_small_batches_by_default(monkeypatch):
    from ocrllm.ocr import llama

    seen = []

    class Process:
        def __init__(self, command, **_):
            seen.extend(command)

    monkeypatch.setattr(llama.subprocess, "Popen", Process)
    monkeypatch.setattr(llama.LlamaServer, "_wait_until_ready", lambda self: None)
    llama.LlamaServer("model.gguf")
    assert seen[seen.index("-ub") + 1] == "64"
