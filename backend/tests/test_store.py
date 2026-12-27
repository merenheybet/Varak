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
    again = Store(tmp_path / "test.db")
    assert again.next_page((document, 2))["number"] == 2
    again.close()


def test_deleting_a_document_removes_everything(store, document):
    store.delete_document(document)
    assert store.document_lines(document) == []
    with pytest.raises(Missing):
        store.document(document)
