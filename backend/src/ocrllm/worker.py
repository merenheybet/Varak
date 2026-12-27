"""Runs OCR in a separate process, so that its memory is freed when it ends."""

import multiprocessing
import threading
import time
from dataclasses import dataclass
from pathlib import Path

LANGUAGES = {
    "en": "latin",
    "de": "latin",
    "tr": "latin",
    "el": "greek",
    "ar": "arabic",
    "ja": "japanese",
}


def choose_engine(language: str, handwritten: bool) -> str:
    """The best engine for each kind of page, from the recorded comparison."""
    script = LANGUAGES[language]
    if script == "arabic":
        return "nuqta-placed"
    if handwritten and script == "latin":
        return "qwen-placed"
    return "ppocr6" if language in ("tr", "ja") else "ppocr5"


@dataclass(frozen=True)
class Task:
    file: Path
    number: int
    language: str
    engine: str


def _direction(polygon: list, script: str, aspect: float) -> str:
    if script == "arabic":
        return "rtl"
    xs, ys = zip(*polygon, strict=True)
    tall = max(ys) - min(ys) > 1.5 * (max(xs) - min(xs)) * aspect
    return "vertical" if script == "japanese" and tall else "ltr"


def _serve(pipe) -> None:
    from ocrllm.ocr.engines import ENGINES
    from ocrllm.ocr.images import load_page

    name, engine = None, None
    try:
        while True:
            task = pipe.recv()
            try:
                if task.engine != name:
                    if engine:
                        engine.close()
                    name, engine = None, None
                    engine = ENGINES[task.engine]()
                    name = task.engine
                script = LANGUAGES[task.language]
                image = load_page(task.file, task.number)
                aspect = image.width / image.height
                lines = [
                    {
                        "text": line.text,
                        "polygon": line.polygon,
                        "confidence": line.confidence,
                        "direction": _direction(line.polygon, script, aspect),
                    }
                    for line in engine.read(image, script)
                    if line.text.strip()
                ]
                pipe.send(("lines", lines))
            except Exception as problem:
                pipe.send(("error", f"{type(problem).__name__}: {problem}"[:500]))
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        if engine:
            engine.close()


class OcrProcess:
    """Starts when needed and ends after a quiet period."""

    def __init__(self, idle_seconds: float = 20):
        self._idle = idle_seconds
        self._context = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._process = None
        self._pipe = None
        self._timer: threading.Timer | None = None
        self._engine = ""

    def close_large(self) -> None:
        """Ends the process if it holds a large model."""
        if self._engine == "qwen-placed":
            self.close()

    def read(self, task: Task) -> list[dict]:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            if self._process is None or not self._process.is_alive():
                self._start()
            try:
                self._engine = task.engine
                self._pipe.send(task)
                kind, value = self._pipe.recv()
            except (EOFError, OSError) as problem:
                self._stop()
                raise RuntimeError("the OCR process stopped unexpectedly") from problem
            self._timer = threading.Timer(self._idle, self.close)
            self._timer.daemon = True
            self._timer.start()
        if kind == "error":
            raise RuntimeError(value)
        return value

    def _start(self) -> None:
        self._pipe, other = self._context.Pipe()
        self._process = self._context.Process(target=_serve, args=(other,), daemon=True)
        self._process.start()
        # Only the child may hold this end, or it would never notice that we are gone.
        other.close()

    def _stop(self) -> None:
        if self._pipe:
            self._pipe.close()
        if self._process:
            # Closing the pipe lets the engine shut down its own helper processes.
            self._process.join(15)
            if self._process.is_alive():
                self._process.terminate()
                self._process.join(5)
        self._process = self._pipe = None
        self._engine = ""

    def close(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._stop()


class Queue:
    """Reads one page at a time and reports every step."""

    def __init__(self, store, read, files: Path, report, make_way=lambda engine: None):
        """make_way is called with the engine's name before each page."""
        self._store = store
        self._read = read
        self._files = files
        self._report = report
        self._make_way = make_way
        self._wake = threading.Event()
        self._stopping = False
        self.paused = False
        self.viewed: tuple[str, int] | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()

    def _run(self) -> None:
        while not self._stopping:
            page = None if self.paused else self._store.next_page(self.viewed)
            if page is None:
                self._wake.wait(1)
                self._wake.clear()
                continue
            self.read_page(page)

    def read_page(self, page: dict) -> None:
        def report(status: str) -> None:
            self._report(
                {
                    "type": "page",
                    "document": page["document_id"],
                    "number": page["number"],
                    "status": status,
                }
            )

        engine = choose_engine(page["language"], bool(page["handwritten"]))
        self._store.set_status(page["id"], "running", engine=engine)
        report("running")
        start = time.perf_counter()
        try:
            self._make_way(engine)
            task = Task(
                self._files / page["file"], page["number"], page["language"], engine
            )
            lines = self._read(task)
            self._store.replace_lines(page["id"], lines)
            seconds = time.perf_counter() - start
            self._store.set_status(page["id"], "done", seconds=seconds)
            report("done")
        except Exception as problem:
            # The document may have been deleted while it was being read.
            self._store.set_status(page["id"], "failed", error=str(problem))
            report("failed")
