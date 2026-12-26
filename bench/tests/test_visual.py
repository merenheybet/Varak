import json

from PIL import Image

from ocrbench.visual import check_line, judge, pick, verdict

BOX = [[0, 0], [1, 0], [1, 1], [0, 1]]


def line(text, confidence):
    return {"text": text, "confidence": confidence, "polygon": BOX}


class Server:
    def ask(self, prompt, image, schema):
        self.prompt = prompt
        return json.dumps({"text": "a modern city"})


def test_pick_takes_least_certain_usable_lines():
    lines = [line("certain line", 0.99), line("ab", 0.1), line("doubtful line", 0.5)]
    assert [x["text"] for x in pick(lines, 1)] == ["doubtful line"]


def test_ocr_text_is_only_shown_as_hint():
    server, image = Server(), Image.new("RGB", (20, 10))
    assert check_line(server, image, line("a modem city", 0.5), True)["text"] == (
        "a modern city"
    )
    assert "modem" in server.prompt
    check_line(server, image, line("a modem city", 0.5), False)
    assert "modem" not in server.prompt


def test_judge_counts_remaining_errors():
    result = judge("a modem city", "a modern city", "in a modern city", "latin")
    assert (result["errors_before"], result["errors_after"]) == (2, 0)
    assert verdict(result) == "improved"


def test_leaving_text_out_counts_as_damage():
    result = judge("a modem city", "city", "in a modern city", "latin")
    assert verdict(result) == "damaged"
