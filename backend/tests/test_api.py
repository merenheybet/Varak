import io
import json
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from ocrllm.api import _trim, create_app

BOX = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.2], [0.1, 0.2]]
LOW = [[x, y + 0.2] for x, y in BOX]
HEADERS = {"Authorization": "Bearer secret"}


def fake_read(task):
    if task.number == 2:
        raise RuntimeError("cannot read this page")
    texts = ["Callough and Callough", "in Calloughs para-"]
    return [
        {"text": t, "polygon": p, "confidence": 0.9, "direction": "ltr"}
        for t, p in zip(texts, (BOX, LOW), strict=True)
    ]


class FakeModels:
    """Answers with whatever a test puts into plan."""

    def __init__(self):
        self.plan = {}
        self.prompts = []

    def think(self, prompt, schema):
        self.prompts.append(prompt)
        if isinstance(self.plan, Exception):
            raise self.plan
        return json.dumps({"find": "", "replace": "", "answer": ""} | self.plan)

    def look(self, file, number, line):
        return "Gallough and Callough"

    def prepare(self):
        pass

    close = prepare

    def make_way(self, engine):
        pass


@pytest.fixture
def models():
    return FakeModels()


@pytest.fixture
def client(tmp_path, models):
    app = create_app(tmp_path, "secret", read=fake_read, models=models)
    with TestClient(app, base_url="http://127.0.0.1", headers=HEADERS) as client:
        yield client


def picture(pages=1):
    frames = [Image.new("RGB", (400, 600), "white") for _ in range(pages)]
    data = io.BytesIO()
    frames[0].save(data, "PDF", save_all=True, append_images=frames[1:])
    return data.getvalue()


@pytest.fixture
def document(client):
    answer = client.post(
        "/api/v1/documents",
        files={"file": ("a.pdf", picture(2))},
        data={"language": "en"},
    )
    assert answer.status_code == 201
    path = f"/api/v1/documents/{answer.json()['id']}"
    for _ in range(100):
        pages = client.get(path).json()["pages"]
        if all(p["status"] in ("done", "failed") for p in pages):
            return path
        time.sleep(0.02)
    raise AssertionError("OCR did not finish")


def test_access_needs_token_and_local_host(client):
    url = "/api/v1/documents"
    assert client.get(url, headers={"Authorization": "Bearer no"}).status_code == 401
    assert client.get(url, headers={"Host": "evil.example"}).status_code == 403
    assert client.get(url, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get(url, headers={"Origin": "http://localhost:5173"}).status_code == 200


def test_one_bad_page_does_not_stop_the_others(client, document):
    first, second = client.get(document).json()["pages"]
    assert (first["status"], first["engine"]) == ("done", "ppocr5")
    assert second["status"] == "failed" and "cannot read" in second["error"]


def test_page_has_words_with_positions(client, document):
    page = client.get(f"{document}/pages/1").json()
    line = page["lines"][0]
    assert [line["text"][w["start"] : w["end"]] for w in line["words"]] == [
        "Callough",
        "and",
        "Callough",
    ]
    assert sum(page["paragraphs"], []) == [x["id"] for x in page["lines"]]


def test_page_image(client, document):
    answer = client.get(f"{document}/pages/1/image?width=250")
    assert Image.open(io.BytesIO(answer.content)).width == 300
    assert client.get(f"{document}/pages/9/image").status_code == 404


def test_replace_everywhere_and_undo(client, document):
    found = client.post(f"{document}/search", json={"query": "Callough"}).json()
    assert [m["exact"] for m in found] == [True, True, False]
    places = [
        {k: m[k] for k in ("line", "start", "end")} | {"found": "Callough"}
        for m in found
        if m["exact"]
    ]
    body = {"replacement": "Gal", "places": places}
    assert client.post(f"{document}/replace", json=body).json()["lines"] == 1

    def texts():
        return [x["text"] for x in client.get(f"{document}/pages/1").json()["lines"]]

    assert texts() == ["Gal and Gal", "in Calloughs para-"]
    assert client.post(f"{document}/replace", json=body).status_code == 409
    assert "Gal" in client.post(f"{document}/undo").json()["label"]
    assert texts()[0] == "Callough and Callough"
    overlapping = {"replacement": "x", "places": [places[0], places[0]]}
    assert client.post(f"{document}/replace", json=overlapping).status_code == 409


def test_edit_line_keeps_history_and_refuses_stale_edits(client, document):
    line = client.get(f"{document}/pages/1").json()["lines"][0]
    url = f"/api/v1/lines/{line['id']}"
    edit = {"text": "new\n text", "expected": line["text"]}
    changed = client.patch(url, json=edit).json()["lines"][0]
    assert changed["text"] == "new text" and changed["edited"]
    assert changed["original"] == line["text"]
    assert client.patch(url, json=edit).status_code == 409
    assert client.get(f"{url}/history").json()[0]["after"] == "new text"


def test_bad_files_are_refused(client):
    def send(name, content):
        return client.post(
            "/api/v1/documents", files={"file": (name, content)}, data={"language": "en"}
        )

    assert send("a.exe", b"x").status_code == 415
    assert send("a.pdf", b"not a pdf").status_code == 422
    assert client.get("/api/v1/documents").json() == []


def test_delete_removes_files(client, document, tmp_path):
    client.get(f"{document}/pages/1/image")
    assert client.delete(document).status_code == 204
    assert client.get(document).status_code == 404
    assert not list((tmp_path / "files").iterdir())
    assert not list((tmp_path / "cache").rglob("*.jpg"))


def test_cache_keeps_recent_images(tmp_path):
    import os

    for age, name in enumerate(("new", "old")):
        file = tmp_path / f"{name}.jpg"
        file.write_bytes(b"x" * 10)
        os.utime(file, (1000 - age, 1000 - age))
    _trim(tmp_path, 15)
    assert [f.name for f in tmp_path.iterdir()] == ["new.jpg"]


def test_contract_file_is_up_to_date(tmp_path):
    from pathlib import Path

    saved = Path(__file__).parents[1] / "openapi.json"
    current = create_app(tmp_path, "secret").openapi()
    assert json.loads(saved.read_text("utf-8")) == json.loads(json.dumps(current))


def ask(client, document, text, **options):
    body = {"text": text, "page": 1} | options
    assert client.post(f"{document}/messages", json=body).status_code == 202
    for _ in range(100):
        last = client.get(f"{document}/messages").json()[-1]
        if last["state"] != "thinking":
            return last
        time.sleep(0.02)
    raise AssertionError("no answer")


def page_texts(client, document):
    return [x["text"] for x in client.get(f"{document}/pages/1").json()["lines"]]


REPLACE = {"action": "replace_everywhere", "find": "Callough", "replace": "Gal"}


def test_chat_previews_first_and_applies_only_what_was_chosen(client, document, models):
    models.plan = REPLACE
    answer = ask(client, document, "replace it")
    assert answer["state"] == "open"
    assert [m["exact"] for m in answer["proposal"]["matches"]] == [True, True, False]
    assert page_texts(client, document)[0] == "Callough and Callough"
    url = f"/api/v1/messages/{answer['id']}"
    done = client.post(f"{url}/apply", json={"matches": [1]}).json()
    assert done["state"] == "applied"
    assert page_texts(client, document)[0] == "Callough and Gal"
    assert client.post(f"{url}/apply", json={"matches": [0]}).status_code == 409
    client.post(f"{document}/undo")
    assert page_texts(client, document)[0] == "Callough and Callough"


def test_auto_apply_leaves_uncertain_matches_alone(client, document, models):
    models.plan = REPLACE
    answer = ask(client, document, "replace it", auto_apply=True)
    assert answer["state"] == "applied" and "1 uncertain" in answer["text"]
    assert page_texts(client, document) == ["Gal and Gal", "in Calloughs para-"]


def test_comment_on_selected_text(client, document, models):
    line = client.get(f"{document}/pages/1").json()["lines"][0]
    anchor = {"line": line["id"], "start": 0, "end": 8, "found": "Callough"}
    models.plan = {"action": "change_selection", "replace": "Mr Gal"}
    answer = ask(client, document, "should be Mr Gal", anchor=anchor)
    assert answer["quote"] == "Callough" and answer["line_id"] == line["id"]
    assert '(selected: "Callough")' in models.prompts[-1]
    client.post(f"/api/v1/messages/{answer['id']}/apply", json={"matches": [0]})
    assert page_texts(client, document)[0] == "Mr Gal and Callough"
    stale = {"text": "x", "page": 1, "anchor": anchor}
    assert client.post(f"{document}/messages", json=stale).status_code == 409


def test_fix_selection_reads_the_scan(client, document, models):
    line = client.get(f"{document}/pages/1").json()["lines"][0]
    anchor = {"line": line["id"], "start": 0, "end": 8, "found": "Callough"}
    models.plan = {"action": "fix_selection"}
    answer = ask(client, document, "fix this", anchor=anchor)
    assert answer["proposal"]["replacement"] == "Gallough and Callough"


def test_other_answers(client, document, models):
    models.plan = {"action": "fix_selection"}
    assert "select" in ask(client, document, "fix this")["text"]
    models.plan = REPLACE | {"find": "Nobody"}
    assert "found no" in ask(client, document, "x")["text"]
    models.plan = {"action": "find", "find": "para"}
    assert ask(client, document, "x")["state"] == "found"
    models.plan = {"action": "answer", "answer": "Hello."}
    assert ask(client, document, "hi")["text"] == "Hello."
    models.plan = RuntimeError("model crashed")
    assert ask(client, document, "x")["state"] == "failed"
    client.delete(f"{document}/messages")
    assert client.get(f"{document}/messages").json() == []


def test_rejected_suggestion_changes_nothing(client, document, models):
    models.plan = REPLACE
    answer = ask(client, document, "x")
    url = f"/api/v1/messages/{answer['id']}"
    assert client.post(f"{url}/reject").json()["state"] == "rejected"
    assert client.post(f"{url}/apply", json={"matches": [0]}).status_code == 409


def test_desktop_window_may_ask_without_token(client):
    url = "/api/v1/documents"
    ask = {"Access-Control-Request-Method": "GET", "Authorization": ""}
    answer = client.options(url, headers=ask | {"Origin": "tauri://localhost"})
    assert answer.headers["access-control-allow-origin"] == "tauri://localhost"
    other = client.options(url, headers=ask | {"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    answer = client.get(url, headers={"Origin": "tauri://localhost"})
    assert answer.status_code == 200
