import io
import json
import os
import zipfile

import pytest
from PIL import Image

from ocrllm import cli
from ocrllm.locks import Lock
from ocrllm.remote import Offline
from ocrllm.store import Store
from ocrllm.worker import READING


class Keys:
    def get(self, name):
        return None


class Reader:
    """Reads "Page N of name. It is modem." and remembers what it was asked."""

    def __init__(self):
        self.read = []
        self.fails = {}

    def __call__(self, task):
        self.read.append((task.file.name, task.number))
        problem = self.fails.get(task.number)
        if problem:
            raise problem
        text = f"Page {task.number} of {task.file.stem}. It is modem."
        words = text.split()
        box = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.14], [0.1, 0.14]]
        line = {
            "text": text,
            "polygon": box,
            "confidence": 0.9,
            "direction": "ltr",
            "marks": None,
            "doubts": [0.9 if word == "modem." else 0.0 for word in words],
            "highlights": [],
            "block": 0,
            "kind": "text",
        }
        return {"lines": [line], "angle": 0, "aspect": 0.7}


def scan(path, pages=1):
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = [Image.new("RGB", (70, 100), "white") for _ in range(pages)]
    kind = "PDF" if path.suffix == ".pdf" else None
    more = {"save_all": True, "append_images": frames[1:]} if kind else {}
    frames[0].save(path, kind, **more)
    return path


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("OCRLLM_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def reader():
    return Reader()


@pytest.fixture
def run(data, reader):
    return lambda *words: cli.main([str(x) for x in words], reader, Keys())


def names(folder):
    return sorted(str(x.relative_to(folder)) for x in folder.rglob("*") if x.is_file())


def test_word_next_to_the_scan_is_the_default(run, tmp_path):
    assert run(scan(tmp_path / "in/a.pdf", 2)) == 0
    assert names(tmp_path / "in") == ["a.docx", "a.pdf"]
    with zipfile.ZipFile(tmp_path / "in/a.docx") as file:
        assert "Page 2 of a" in file.read("word/document.xml").decode()


def test_folders_formats_and_output_keep_the_structure(run, reader, tmp_path):
    books = tmp_path / "books"
    scan(books / "a.pdf")
    scan(books / "old/b.png")
    scan(books / ".hidden/c.png")
    (books / "notes.txt").write_text("no scan")
    assert run(books, "-f", "txt", "-o", tmp_path / "flat") == 0
    assert names(tmp_path / "flat") == ["a.txt"]
    out = books / "out"
    assert run(books, "-r", "-f", "txt", "-f", "pdf", "-o", out) == 0
    assert names(out) == ["a.pdf", "a.txt", "old/b.pdf", "old/b.txt"]
    # What was read before is used again, and results are not taken for scans.
    assert reader.read == [("a.pdf", 1), ("b.png", 1)]
    assert run(books, "-r", "-f", "txt", "-o", out) == 0
    assert len(reader.read) == 2


def test_the_scan_is_never_replaced(run, reader, tmp_path):
    source = scan(tmp_path / "a.pdf")
    before = source.read_bytes()
    assert run(source, "-f", "pdf") == 0
    assert source.read_bytes() == before
    assert (tmp_path / "a.ocr.pdf").exists()
    assert run(tmp_path, "-f", "txt") == 0
    assert not (tmp_path / "a.ocr.txt").exists()


def test_same_names_do_not_replace_each_other(run, tmp_path):
    scan(tmp_path / "in/a.pdf"), scan(tmp_path / "in/a.png")
    assert run(tmp_path / "in/a.pdf", "-f", "txt") == 0
    assert run(tmp_path / "in", "-f", "txt") == 0
    assert names(tmp_path / "in") == ["a.pdf", "a.pdf.txt", "a.png", "a.png.txt"]
    scan(tmp_path / "x/b.png"), scan(tmp_path / "y/b.png")
    out = tmp_path / "out"
    assert run(tmp_path / "x/b.png", tmp_path / "y/b.png", "-o", out) == 2
    assert not out.exists()


def test_files_of_others_and_corrected_ones_are_left_alone(run, reader, tmp_path, capsys):
    source = scan(tmp_path / "a.png")
    result = tmp_path / "a.txt"
    result.write_text("mine")
    assert run(source, "-f", "txt") == 0
    assert result.read_text() == "mine" and not reader.read
    assert "left alone" in capsys.readouterr().err
    assert run(source, "-f", "txt", "--force") == 0
    assert "modem." in result.read_text()
    # Another wish is written again, without another reading.
    assert run(source, "-f", "txt", "--mark") == 0
    assert "modem(?)." in result.read_text() and len(reader.read) == 1
    result.write_text("It is modern.")
    os.utime(result, (1, 1))
    assert run(source, "-f", "txt") == 0
    assert result.read_text() == "It is modern."


def test_a_changed_scan_is_read_again(run, reader, tmp_path):
    source = scan(tmp_path / "a.pdf")
    run(source, "-f", "txt")
    scan(source, 2)
    assert run(source, "-f", "txt") == 0
    assert "Page 2" in (tmp_path / "a.txt").read_text()


def test_printing(run, tmp_path, capsys):
    assert run(scan(tmp_path / "a.pdf", 3), "--pages", "2", "--mark", "-o", "-") == 0
    shown = capsys.readouterr()
    assert shown.out == "Page 2 of a. It is modem(?).\n"
    assert names(tmp_path)[-1] != "a.txt"


def test_only_chosen_pages(run, reader, tmp_path):
    source = scan(tmp_path / "a.pdf", 5)
    assert run(source, "--pages", "1,3-4", "-f", "txt") == 0
    assert [number for _, number in reader.read] == [1, 3, 4]
    assert run(source, "--pages", "4-", "-f", "md") == 0
    assert [number for _, number in reader.read] == [1, 3, 4, 5]
    assert run(source, "--pages", "9") == 1


def test_bad_files_and_pages_do_not_stop_the_rest(run, reader, tmp_path, capsys):
    (tmp_path / "in").mkdir()
    (tmp_path / "in/a.pdf").write_text("broken")
    scan(tmp_path / "in/b.pdf", 3)
    reader.fails[2] = ValueError("too blurry")
    assert run(tmp_path / "in", tmp_path / "gone.pdf", "-f", "txt") == 1
    shown = capsys.readouterr().err
    assert "a.pdf: this file is damaged" in shown
    assert "gone.pdf: there is no such file" in shown
    assert "could not read page 2: too blurry" in shown
    text = (tmp_path / "in/b.txt").read_text()
    assert "Page 1 of" in text and "Page 3 of" in text
    # The page gets another chance, and only that one.
    reader.fails.clear()
    reader.read.clear()
    assert run(tmp_path / "in/b.pdf", "-f", "txt") == 0
    assert reader.read == [("b.pdf", 2)]
    assert "Page 2 of" in (tmp_path / "in/b.txt").read_text()


def test_goes_on_after_the_server_was_gone(run, reader, tmp_path, capsys):
    source = scan(tmp_path / "a.pdf", 3)
    reader.fails[2] = Offline("The server does not answer")
    assert run(source, "-f", "txt") == 1
    assert "The server does not answer" in capsys.readouterr().err
    assert not (tmp_path / "a.txt").exists()
    reader.fails.clear()
    reader.read.clear()
    assert run(source, "-f", "txt") == 0
    assert [number for _, number in reader.read] == [2, 3]


def test_unfinished_files_of_another_run_wait(run, reader, tmp_path):
    first, second = scan(tmp_path / "a.pdf", 3), scan(tmp_path / "b.pdf")
    reader.fails[2] = Offline("gone")
    run(first)
    reader.fails.clear()
    reader.read.clear()
    assert run(second) == 0
    assert reader.read == [("b.pdf", 1)]


def test_dry_run_reads_and_writes_nothing(run, reader, tmp_path, capsys):
    source = scan(tmp_path / "in/a.pdf", 40)
    assert run(source, "--dry-run", "--accurate") == 0
    shown = capsys.readouterr().out
    assert "40 pages to read" in shown and "about 33 min" in shown
    assert not reader.read and names(tmp_path / "in") == ["a.pdf"]


def test_report_lists_doubtful_words(run, reader, tmp_path, capsys):
    source = scan(tmp_path / "a.pdf", 2)
    assert run(source, "--report") == 0
    shown = capsys.readouterr().out
    assert "2 words to check" in shown and "page 2: modem." in shown
    # Also later, when the file is there already.
    assert run(source, "--report") == 0
    assert "2 words to check" in capsys.readouterr().out and len(reader.read) == 2


def test_add_puts_the_file_into_the_app_once(run, data, tmp_path):
    source = scan(tmp_path / "a.pdf", 3)
    app = Store(data / "ocrllm.db")
    own = app.add_document("mine", "x.pdf", "en", False, [1.0])
    app.set_status(app.page(own, 1)["id"], "running")
    assert run(source, "--pages", "1-2", "--add") == 0
    assert run(source, "--pages", "1-2", "--add") == 0
    found = {x["name"]: x for x in app.documents()}
    assert set(found) == {"mine", "a.pdf"}
    # The app was not disturbed at its own work.
    assert found["mine"]["pages"][0]["status"] == "running"
    added = found["a.pdf"]
    assert [p["status"] for p in added["pages"]] == ["done", "done", "cancelled"]
    assert (data / "files" / added["file"]).read_bytes() == source.read_bytes()
    assert app.document_lines(added["id"])[0]["text"].startswith("Page 1 of a")
    app.close()


def test_locked_pdfs(run, data, tmp_path, monkeypatch, capsys):
    from pypdf import PdfWriter

    writer = PdfWriter(clone_from=io.BytesIO(scan(tmp_path / "p.pdf").read_bytes()))
    writer.encrypt("secret", algorithm="RC4-128")
    locked = tmp_path / "in/a.pdf"
    locked.parent.mkdir()
    writer.write(locked)
    assert run(locked, "-f", "txt") == 1
    assert "Use --password" in capsys.readouterr().err
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "wrong")
    assert run(locked, "-f", "txt", "--password") == 1
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "secret")
    assert run(locked, "-f", "txt", "--password") == 0
    # No copy without its password stays behind.
    assert not list((data / "cli/files").glob("*"))


def test_waits_for_the_app(run, reader, data, tmp_path):
    import threading

    app = Lock(data / READING)
    assert app.take()
    timer = threading.Timer(0.7, app.give)
    timer.start()
    assert run(scan(tmp_path / "a.png"), "-f", "txt") == 0
    assert not timer.is_alive() and len(reader.read) == 1


def test_one_run_at_a_time(run, data, tmp_path, capsys):
    other = Lock(data / "cli/run.lock")
    assert other.take()
    assert run(scan(tmp_path / "a.png")) == 2
    assert "already reading" in capsys.readouterr().err
    other.give()


@pytest.mark.parametrize(
    "words",
    [["-f", "odt"], ["-o", "x.docx"], ["-o", "-", "-f", "pdf"], ["--pages", "5-2"]],
)
def test_wrong_options(run, tmp_path, words):
    with pytest.raises(SystemExit) as end:
        run(scan(tmp_path / "a.png"), *words)
    assert end.value.code == 2


def test_server_has_to_be_set_up(run, tmp_path, capsys):
    assert run(scan(tmp_path / "a.png"), "--server") == 2
    assert "set up" in capsys.readouterr().err


def test_mark_takes_an_amount_but_no_file():
    assert cli._arguments(["--mark", "a.pdf"]).mark == "few"
    assert cli._arguments(["a.pdf", "--mark", "many"]).mark == "many"
    assert cli._arguments(["a.pdf"]).mark is None
    assert json.dumps(cli._arguments(["a.pdf"]).format) == '["docx"]'
