import pytest

from ocrllm.store import Conflict, Missing, Store

BOX = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.2], [0.1, 0.2]]
LOW = [[x, y + 0.3] for x, y in BOX]


def line(text, polygon=BOX):
    return {"polygon": polygon, "direction": "ltr", "text": text, "confidence": 0.9}


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "test.db")
    yield store
    store.close()


@pytest.fixture
def document(store):
    key = store.add_document("a.pdf", "a.pdf", "en", False, [0.7, 0.7, 0.7])
    page = store.page(key, 1)
    store.replace_lines(page["id"], [line("a modem city"), line("old modem", LOW)])
    return key


def texts(store, document):
    return [x["text"] for x in store.document_lines(document)]


def test_one_step_changes_and_undoes_several_lines(store, document):
    a, b = store.document_lines(document)
    store.change(
        document,
        {a["id"]: (a["text"], "a modern city"), b["id"]: (b["text"], "old modern")},
        "user",
        "replace",
    )
    assert texts(store, document) == ["a modern city", "old modern"]
    assert store.step(document, back=True)["label"] == "replace"
    assert texts(store, document) == ["a modem city", "old modem"]
    assert not store.line(a["id"])["edited"]
    store.step(document, back=False)
    assert texts(store, document) == ["a modern city", "old modern"]
    assert store.step(document, back=False) is None


def test_stale_change_is_refused_and_changes_nothing(store, document):
    a, b = store.document_lines(document)
    with pytest.raises(Conflict):
        store.change(
            document, {a["id"]: (a["text"], "x"), b["id"]: ("stale", "y")}, "ai", "z"
        )
    assert texts(store, document) == ["a modem city", "old modem"]


def test_lines_of_other_documents_cannot_be_changed(store, document):
    other = store.add_document("b.pdf", "b.pdf", "en", False, [0.7])
    a = store.document_lines(document)[0]
    with pytest.raises(Missing):
        store.change(other, {a["id"]: (a["text"], "x")}, "ai", "z")


def test_new_ocr_keeps_edited_lines(store, document):
    a = store.document_lines(document)[0]
    store.change(document, {a["id"]: (a["text"], "my text")}, "user", "edit")
    page = store.page(document, 1)
    store.replace_lines(page["id"], [line("other", LOW), line("ocr again")])
    assert texts(store, document) == ["other", "my text"]
    assert store.line(a["id"])["original"] == "a modem city"


def test_viewed_page_goes_first_and_interrupted_work_restarts(store, document, tmp_path):
    assert store.next_page(None)["number"] == 1
    page = store.next_page((document, 2))
    assert page["number"] == 2
    store.set_status(page["id"], "running")
    assert store.next_page((document, 2))["number"] == 3
    # A page number says nothing about the other documents.
    assert store.next_page(("another", 3))["number"] == 1
    again = Store(tmp_path / "test.db")
    assert again.next_page((document, 2))["number"] == 2
    again.close()


def test_deleting_a_document_removes_everything(store, document):
    store.delete_document(document)
    assert store.document_lines(document) == []
    with pytest.raises(Missing):
        store.document(document)


def test_database_of_an_older_version_is_upgraded(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE documents (id TEXT PRIMARY KEY, name TEXT NOT NULL,
          file TEXT NOT NULL, language TEXT NOT NULL, handwritten INTEGER NOT NULL,
          created REAL NOT NULL);
        CREATE TABLE pages (id INTEGER PRIMARY KEY, document_id TEXT NOT NULL,
          number INTEGER NOT NULL, aspect REAL NOT NULL,
          status TEXT NOT NULL DEFAULT 'queued', error TEXT, engine TEXT, seconds REAL);
        CREATE TABLE lines (id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL,
          place REAL NOT NULL, polygon TEXT NOT NULL, direction TEXT NOT NULL,
          original TEXT NOT NULL, text TEXT NOT NULL, confidence REAL,
          edited INTEGER NOT NULL DEFAULT 0);
        INSERT INTO documents VALUES ('a', 'a.pdf', 'f', 'en', 0, 1);
        INSERT INTO pages VALUES (1, 'a', 1, 0.7, 'done', NULL, 'ppocr5', 1);
        INSERT INTO lines VALUES (1, 1, 0, '[[0,0],[1,0],[1,1],[0,1]]', 'ltr',
          'my text', 'my text', 0.9, 0);
    """)
    old.commit()
    old.close()
    for _ in range(2):
        store = Store(path)
        assert store.document("a")["reader"] == "local"
        assert store.lines(1)[0]["text"] == "my text"
        assert store.lines(1)[0]["marks"] is None
        store.close()


def test_page_number_stuck_to_the_text_is_separated(store):
    key = store.add_document("b.pdf", "b.pdf", "ar", False, [0.7] * 5)

    def read(number, texts, narrow=False):
        rows = []
        for n, text in enumerate(texts):
            right = 0.15 if n == 0 and narrow else 0.9
            top = 0.05 + n / 20
            box = [[0.1, top], [right, top], [right, top + 0.02], [0.1, top + 0.02]]
            rows.append(line(text, box) | {"marks": [[0, 0.1], [0.2, 1]]})
        store.replace_lines(store.page(key, number)["id"], rows)

    body = ["one two", "three four", "five six", "seven eight"]
    for number in (1, 2, 3):
        read(number, [str(number + 10), *body])
    read(4, ["14 one", *body[1:]])
    read(5, ["15 one", *body], narrow=True)
    assert store.settle_page_numbers(key) == 2
    assert store.settle_page_numbers(key) == 0
    page4 = store.lines(store.page(key, 4)["id"])
    assert [(x["text"], x["role"]) for x in page4[:2]] == [
        ("14", "page_number"),
        ("one", "text"),
    ]
    assert page4[1]["marks"] == [[0.2, 1]]
    page5 = store.lines(store.page(key, 5)["id"])
    assert [x["text"] for x in page5[:2]] == ["15", "one one two"]
