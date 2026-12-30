import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from ocrllm.remote import Offline
from ocrllm.store import Store
from ocrllm.worker import OcrProcess, Queue, Task, choose_engine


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


@pytest.fixture
def server():
    """A computer that takes a moment for each page and counts how many wait for it."""
    seen = {"now": 0, "most": 0}
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            with lock:
                seen["now"] += 1
                seen["most"] = max(seen["most"], seen["now"])
            time.sleep(0.8)
            with lock:
                seen["now"] -= 1
            message = {"message": {"content": "Invoice 12.05.2024"}, "finish_reason": "stop"}
            body = json.dumps({"choices": [message]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seen["url"] = f"http://127.0.0.1:{server.server_address[1]}"
    yield seen
    server.shutdown()
    server.server_close()


def test_pages_wait_for_a_server_side_by_side(tmp_path, server):
    image = Image.new("RGB", (900, 300), "white")
    font = ImageFont.load_default(size=48)
    ImageDraw.Draw(image).text((60, 100), "Invoice 12.05.2024", font=font, fill="black")
    image.save(tmp_path / "a.png")
    remote = {"url": server["url"], "model": "", "key": "", "kind": "server"}
    task = Task(tmp_path / "a.png", 1, "en", "server", remote)
    process = OcrProcess(idle_seconds=60)
    results, threads = [], []
    try:
        for _ in range(4):
            read = threading.Thread(target=lambda: results.append(process.read(task)))
            threads.append(read)
            read.start()
        for thread in threads:
            thread.join(60)
        assert [x["lines"][0]["text"] for x in results] == ["Invoice 12.05.2024"] * 4
        assert server["most"] > 1
        # The next one for this computer still works.
        assert process.read(Task(tmp_path / "a.png", 1, "en", "ppocr5"))["lines"]
    finally:
        process.close()


def test_queue_sends_several_pages_but_reads_one_at_a_time_here(tmp_path):
    store = Store(tmp_path / "a.db")
    key = store.add_document("a.pdf", "a", "en", False, [0.7] * 8, reader="server")
    for page in (4, 5):
        store.queue(key, page, "fast")
    now, most, lock = [], {"server": 0, "here": 0, "mixed": 0}, threading.Lock()

    def read(task):
        kind = "server" if task.remote else "here"
        with lock:
            now.append(kind)
            most[kind] = max(most[kind], now.count(kind))
            most["mixed"] = max(most["mixed"], len(set(now)))
        time.sleep(0.05)
        with lock:
            now.remove(kind)
        if task.number == 7:
            raise RuntimeError("bad page")
        return {"lines": [], "angle": 0.0, "aspect": 0.7}

    queue = Queue(
        store, read, tmp_path, lambda event: None, remote=lambda name: {"url": "x"}, at_once=lambda name: 3
    )
    queue.start()
    for _ in range(100):
        states = [x["status"] for x in store.document(key)["pages"]]
        if not {"queued", "running"} & set(states):
            break
        time.sleep(0.05)
    queue.stop()
    assert states == ["done"] * 6 + ["failed", "done"]
    assert most["server"] in (2, 3) and most["here"] == 1 and most["mixed"] == 1
    store.close()


def test_reading_pauses_when_the_server_is_gone(tmp_path):
    store, told, gone = Store(tmp_path / "a.db"), [], [True]
    document = store.add_document("a.pdf", "a", "de", False, [0.7] * 3, reader="server")
    line = {"text": "a", "polygon": [[0, 0], [1, 1]], "confidence": None, "direction": "ltr"}
    line |= {"doubts": [], "block": None, "kind": "text"}

    def read(task):
        if gone[0]:
            raise Offline("The server cannot be reached")
        return {"lines": [line], "angle": 0.0, "aspect": 0.7}

    queue = Queue(store, read, tmp_path, told.append, remote=lambda name: {"url": "x"}, at_once=lambda name: 2)
    queue.start()

    def status():
        return [page["status"] for page in store.document(document)["pages"]]

    def until(done):
        limit = time.monotonic() + 5
        while not done() and time.monotonic() < limit:
            time.sleep(0.02)
        assert done()

    until(lambda: queue.paused and status() == ["queued"] * 3)
    assert queue.reason == "The server cannot be reached"
    assert store.remembered("paused") == "yes" and {"type": "queue"} in told
    gone[0] = False
    queue.pause(False)
    until(lambda: status() == ["done"] * 3)
    assert queue.reason is None
    queue.stop()


def test_reading_gently_rests_after_each_page(tmp_path):
    store, times = Store(tmp_path / "a.db"), []

    def read(task):
        times.append(time.monotonic())
        time.sleep(0.4)
        return {"lines": [], "angle": 0.0, "aspect": 0.7}

    queue = Queue(store, read, tmp_path, lambda event: None)
    queue.set_gentle(True)
    store.add_document("a.pdf", "a", "en", False, [0.7] * 3)
    queue.start()
    limit = time.monotonic() + 5
    while len(times) < 3 and time.monotonic() < limit:
        time.sleep(0.02)
    queue.stop()
    # Each page takes 0.4 seconds, and the rest after it half of that.
    assert all(b - a > 0.55 for a, b in zip(times, times[1:]))
    assert Queue(store, read, tmp_path, lambda event: None).gentle
