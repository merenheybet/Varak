import io
import json
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from ocrllm.api import _trim, create_app
from ocrllm.backup import Backups
from ocrllm.store import Store

BOX = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.2], [0.1, 0.2]]
LOW = [[x, y + 0.2] for x, y in BOX]
HEADERS = {"Authorization": "Bearer secret"}


BROKEN = {2}
DOUBTS = ([0.5, 0.0, 0.25], [0.0, 0.15, 0.0])


def fake_read(task):
    if task.number in BROKEN:
        raise RuntimeError("cannot read this page")
    texts = ["Callough and Callough", "in Calloughs para-"]
    lines = [
        {"text": t, "polygon": p, "confidence": 0.9, "direction": "ltr", "doubts": d}
        | {"block": 0, "kind": "text"}
        for t, p, d in zip(texts, (BOX, LOW), DOUBTS, strict=True)
    ]
    return {"lines": lines, "angle": task.angle or 0.0, "aspect": 0.7}


class FakeModels:
    """Answers with whatever a test puts into plan and answer."""

    constrained = True

    def __init__(self):
        self.plan = {}
        self.answer = "Hello."
        self.prompts = []
        self.helpers = []

    def helper(self, name):
        self.helpers.append(name)
        return self

    def ask(self, prompt, image=None, schema=None):
        self.prompts.append(prompt)
        if image is not None:
            return json.dumps({"text": "Gallough and Callough"})
        if isinstance(self.plan, Exception):
            raise self.plan
        return json.dumps(self.plan)

    def write(self, prompt):
        self.prompts.append(prompt)
        yield from self.answer

    def state(self):
        return {"always_on": True, "ready": True}

    def prepare(self):
        pass

    close = prepare

    def make_way(self, engine):
        pass


class Keys(dict):
    def set(self, name, key):
        self[name] = key

    def delete(self, name):
        self.pop(name, None)


@pytest.fixture
def models():
    return FakeModels()


@pytest.fixture
def client(tmp_path, models):
    app = create_app(tmp_path, "secret", read=fake_read, models=models, keys=Keys())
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
    [section] = page["sections"]
    assert sum(section["paragraphs"], []) == [x["id"] for x in page["lines"]]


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
    assert answer["state"] == "applied" and "1 place stayed" in answer["text"]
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


def test_fix_selection_reads_the_line_above_for_a_split_word(
    client, document, models, monkeypatch
):
    first, second = client.get(f"{document}/pages/1").json()["lines"]
    for line, text in ((first, "ausgegeben"), (second, "werden. Denn")):
        edit = {"text": text, "expected": line["text"]}
        assert client.patch(f"/api/v1/lines/{line['id']}", json=edit).status_code == 200
    scan = {"ausgegeben": "ausgegeben wer-", "werden. Denn": "den. Denn"}
    think = models.ask

    def look(prompt, image=None, schema=None):
        if image is None:
            return think(prompt, image, schema)
        return json.dumps({"text": next(v for k, v in scan.items() if k in prompt)})

    monkeypatch.setattr(models, "ask", look)
    models.plan = {"action": "fix_selection"}
    for line, text, word in (
        (first, "ausgegeben", "ausgegeben"),
        (second, "werden. Denn", "Denn"),
    ):
        start = text.index(word)
        anchor = {"line": line["id"], "start": start, "end": start + len(word)}
        answer = ask(client, document, "fix this", anchor=anchor | {"found": word})
        assert answer["proposal"] is None and "matches what is written" in answer["text"]


def test_other_answers(client, document, models):
    models.plan = {"action": "fix_selection"}
    assert ask(client, document, "fix this")["text"] == "Hello."
    models.plan = REPLACE | {"find": "Nobody"}
    assert "found no" in ask(client, document, "x")["text"]
    models.plan = {"action": "find", "find": "para"}
    assert ask(client, document, "x")["state"] == "found"
    models.plan = {"action": "answer"}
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
    answer = client.options(url, headers=ask | {"Origin": "app://ocrllm"})
    assert answer.headers["access-control-allow-origin"] == "app://ocrllm"
    other = client.options(url, headers=ask | {"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    answer = client.get(url, headers={"Origin": "app://ocrllm"})
    assert answer.status_code == 200


def test_answers_get_the_pages_and_the_progress(client, document, models):
    models.plan = {"action": "answer"}
    models.answer = "**Two** names (page 1)."
    assert ask(client, document, "which names?")["text"] == models.answer
    prompt = models.prompts[-1]
    assert "<page number=1>" in prompt and "Callough and Callough" in prompt
    assert "2 pages, 1 are read" in prompt


def test_helper_is_chosen_per_question(client, document, models):
    models.plan = {"action": "answer"}
    ask(client, document, "hi", helper="cloud")
    assert models.helpers[-1] == "cloud"


def test_change_also_reaches_pages_read_later(client, document, models):
    # Page 2 failed the first time, so it is read after the change.
    models.plan = REPLACE
    answer = ask(client, document, "replace it")
    assert answer["proposal"]["later"] == "Callough"
    assert "1 of 2 pages" in answer["text"]
    url = f"/api/v1/messages/{answer['id']}/apply"
    client.post(url, json={"matches": [0, 1], "later": True})
    BROKEN.clear()
    try:
        client.post(f"{document}/pages/2/ocr")
        for _ in range(100):
            page = client.get(f"{document}/pages/2").json()
            if page["status"] == "done":
                break
            time.sleep(0.02)
        assert page["lines"][0]["text"] == "Gal and Gal"
        # One undo takes back both the change and what came later.
        client.post(f"{document}/undo")
        page = client.get(f"{document}/pages/2").json()
        assert page["lines"][0]["text"] == "Callough and Callough"
        assert page_texts(client, document)[0] == "Callough and Callough"
    finally:
        BROKEN.add(2)


def test_prepare_is_remembered_until_the_user_opens_the_document(client):
    answer = client.post(
        "/api/v1/documents",
        files={"file": ("a.pdf", picture())},
        data={"language": "en", "prepare": "true"},
    ).json()
    assert answer["prepare"] and answer["reader"] == "local"
    url = f"/api/v1/documents/{answer['id']}"
    assert not client.patch(url, json={"prepare": False}).json()["prepare"]


def test_settings_never_show_the_key(client):
    url = "/api/v1/settings"
    assert not client.get(url).json()["cloud"]["ready"]
    body = {"url": "api.example.com/v1", "model": "big", "key": "sk-secret"}
    saved = client.put(f"{url}/cloud", json=body)
    assert saved.json()["cloud"]["ready"] and "sk-secret" not in saved.text
    client.put(f"{url}/cloud", json=body | {"key": None})
    assert client.get(url).json()["cloud"]["has_key"]
    client.put(f"{url}/cloud", json=body | {"key": ""})
    assert not client.get(url).json()["cloud"]["has_key"]
    server = client.put(f"{url}/server", json={"url": "192.168.0.12:8080/v1/"}).json()
    assert server["server"]["url"] == "http://192.168.0.12:8080"
    assert client.get(url).json()["cloud"]["url"] == "https://api.example.com"
    for name, address in (("server", "ftp://x"), ("cloud", "http://api.example.com")):
        bad = client.put(f"{url}/{name}", json={"url": address})
        assert bad.status_code == 422


def test_helpers_must_be_set_up_first(client):
    answer = client.post(
        "/api/v1/documents",
        files={"file": ("a.pdf", picture())},
        data={"language": "en", "reader": "cloud"},
    )
    assert answer.status_code == 422


def test_pause_survives_a_restart(tmp_path):
    for expected in (False, True):
        app = create_app(
            tmp_path, "secret", read=fake_read, models=FakeModels(), keys=Keys()
        )
        with TestClient(app, base_url="http://127.0.0.1", headers=HEADERS) as client:
            assert client.get("/api/v1/queue").json()["paused"] == expected
            client.put("/api/v1/queue", json={"paused": True})


def protected(password):
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(picture())))
    writer.encrypt(password, algorithm="RC4-128")
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


def test_protected_pdf_opens_with_its_password(client, tmp_path):
    def send(**more):
        return client.post(
            "/api/v1/documents",
            files={"file": ("a.pdf", protected("sesame"))},
            data={"language": "en"} | more,
        )

    assert send().status_code == 423
    wrong = send(password="other")
    assert wrong.status_code == 423 and "not the right" in wrong.json()["detail"]
    answer = send(password="sesame")
    assert answer.status_code == 201 and len(answer.json()["pages"]) == 1
    path = f"/api/v1/documents/{answer.json()['id']}/pages/1/image"
    assert client.get(path).status_code == 200
    # Nothing is left of the failed tries.
    assert not list(tmp_path.rglob("*.unlocked"))


def test_page_takes_the_shape_it_was_read_in(client, document):
    page = client.get(f"{document}/pages/1").json()
    assert (page["angle"], page["aspect"]) == (0, 0.7)


def test_doubtful_words_can_be_confirmed(client, document):
    def found(least=2):
        answer = client.get(f"{document}/doubts", params={"least": least}).json()
        return [(x["word"], x["text"]) for x in answer]

    page = client.get(f"{document}/pages/1").json()
    line = page["lines"][0]
    assert [word["doubt"] for word in line["words"]] == [3, 0, 2]
    assert found(3) == [(0, "Callough")]
    assert found(2) == [(0, "Callough"), (2, "Callough")]
    assert len(found(1)) == 3

    url = f"/api/v1/lines/{line['id']}/confirm"
    assert client.post(url, json={"word": 0, "text": "Other"}).status_code == 409
    after = client.post(url, json={"word": 0, "text": "Callough"}).json()
    assert [word["doubt"] for word in after["lines"][0]["words"]] == [0, 0, 2]
    assert found(2) == [(2, "Callough")]


def test_export(client, document):
    def get(**choice):
        return client.get(f"{document}/export", params=choice)

    assert "Callough and Callough" in get(format="txt").text
    assert get(format="docx").content[:2] == b"PK"
    assert get(format="pdf").content[:4] == b"%PDF"
    # The second page could not be read, and there is no third one.
    assert get(format="txt", first=2).status_code == 422
    assert get(format="pdf", first=3).status_code == 422
    assert get(format="odt").status_code == 422


def test_section_can_be_corrected(client, document):
    url = f"{document}/pages/1/sections/0"
    page = client.patch(url, json={"kind": "heading"}).json()
    assert [x["kind"] for x in page["sections"]] == ["heading"]
    assert client.patch(url, json={"kind": "poem"}).status_code == 422
    missing = f"{document}/pages/1/sections/7"
    assert client.patch(missing, json={"kind": "text"}).status_code == 404
    markdown = client.get(f"{document}/export", params={"format": "md"}).text
    assert "## Callough and Callough" in markdown


def test_highlights(client, document):
    line = client.get(f"{document}/pages/1").json()["lines"][0]
    anchor = {"line": line["id"], "start": 0, "end": 8, "found": "Callough"}
    new = {"anchor": anchor, "color": "blue", "note": "who?"}
    answer = client.post(f"{document}/highlights", json=new)
    assert answer.status_code == 201
    [item] = answer.json()["page"]["lines"][0]["highlights"]
    assert (item["start"], item["end"], item["source"]) == (0, 8, "user")
    url = f"/api/v1/highlights/{answer.json()['id']}"
    page = client.patch(url, json={"color": "pink"}).json()
    assert page["lines"][0]["highlights"][0]["note"] == "who?"
    [listed] = client.get(f"{document}/highlights").json()
    assert (listed["page"], listed["color"]) == (1, "pink")
    assert client.patch(url, json={"color": "brown"}).status_code == 422
    assert client.delete(url).json()["lines"][0]["highlights"] == []
    assert client.delete(url).status_code == 404


def test_going_back_to_a_backup(client, document, tmp_path):
    line = client.get(f"{document}/pages/1").json()["lines"][0]
    assert client.get("/api/v1/backups").json() == []
    store = Store(tmp_path / "ocrllm.db")
    Backups(tmp_path / "backups", store).make()
    store.close()
    [backup] = client.get("/api/v1/backups").json()
    edit = {"text": "changed", "expected": line["text"]}
    client.patch(f"/api/v1/lines/{line['id']}", json=edit)
    url = f"/api/v1/backups/{backup['name']}/restore"
    assert client.post(url).status_code == 204
    assert client.get(f"{document}/pages/1").json()["lines"][0]["text"] == line["text"]
    assert client.post("/api/v1/backups/nothing/restore").status_code == 404
    # Without its scan, a document cannot be shown.
    for file in (tmp_path / "files").iterdir():
        file.unlink()
    assert client.post(url).status_code == 204
    assert client.get("/api/v1/documents").json() == []
