import json

from PIL import Image

from ocrbench import cli
from ocrllm.ocr.engines import Line
from ocrbench.pages import load_manifest


class FakeEngine:
    def supports(self, script):
        return script == "latin"

    def read(self, image, script):
        return [Line("a modem city", [[0, 0], [1, 0], [1, 1], [0, 1]], 0.99)]

    def close(self):
        pass


class FakeRuntime:
    def ask(self, prompt, schema):
        if "modem" not in prompt.split("Lines as JSON:")[1]:
            return "not json"
        return json.dumps(
            {"edits": [{"line": 0, "find": "modem", "replace": "modern"}]}
        )

    def close(self):
        pass


def test_full_run(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(cli, "HISTORY", tmp_path / "history.jsonl")
    monkeypatch.setitem(cli.ENGINES, "ppocr5", FakeEngine)
    monkeypatch.setitem(cli.RUNTIMES, "qwen-4b", FakeRuntime)
    Image.new("RGB", (10, 10)).save(tmp_path / "a.png")
    (tmp_path / "manifest.toml").write_text(
        "".join(
            f'[[page]]\nid = "{i}"\nfile = "a.png"\nlanguage = "{s}"\nkind = "print"\n'
            for i, s in (("one", "en"), ("two", "el"))
        )
    )
    pages = load_manifest(tmp_path / "manifest.toml")

    cli.run_ocr(pages, "ppocr5")
    assert list(cli.load("ocr", "ppocr5")["pages"]) == ["one"]

    cli.run_draft(pages, "ppocr5")
    draft = tmp_path / "truth" / "one.draft.txt"
    assert draft.read_text() == "a modem city"

    pages[0].truth.write_text("a modern city")
    cli.run_correct(pages, "qwen-4b", "ppocr5")
    text = cli.report(pages)
    assert "| en | print | ppocr5 | 1 | 15.4% |" in text
    assert "| ppocr5 | none | 0.9 | 1/1 | 0/0 |" in text
    assert "| qwen-4b--ppocr5 | noisy | 1 | 1 | 0 | 0 | 0 |" in text
    assert "| qwen-4b--ppocr5 | clean | 1 | 0 | 0 | 0 | 1 |" in text

    cli.run_record(pages, "v1", "first")
    pages[0].truth.write_text("a modem city")
    cli.run_record(pages, "v2", "second")
    shown = cli.show_history(None, None)
    assert "| v1 |" in shown and "second" in shown
    assert "| 15.4% | 0.0% | not comparable" in shown
