"""Runs OCR in a separate process, so that its memory is freed when it ends."""

import multiprocessing
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ocrllm.search import as_place, find_in, replacements

LANGUAGES = {
    "en": "latin",
    "de": "latin",
    "tr": "latin",
    "el": "greek",
    "ar": "arabic",
    "ja": "japanese",
    # Not chosen, or several languages in one document.
    "auto": "mixed",
}


# Engines that need so much memory that no other large model fits beside them.
LARGE = {"accurate"}


def choose_engine(language: str, accurate: bool) -> str:
    """The best engine for each kind of page, from the recorded comparison."""
    script = LANGUAGES[language]
    if script == "arabic":
        return "nuqta-placed"
    if accurate:
        return "accurate"
    if script == "mixed":
        return "mixed"
    return "ppocr6" if language in ("tr", "ja") else "ppocr5"


@dataclass(frozen=True)
class Task:
    file: Path
    number: int
    language: str
    engine: str
    # How to connect to a helper outside this computer, if one reads this page.
    remote: dict | None = None
    # How far to turn the page. None finds it out.
    angle: float | None = None


def _direction(polygon: list, script: str, aspect: float) -> str:
    if script == "arabic":
        return "rtl"
    xs, ys = zip(*polygon, strict=True)
    tall = max(ys) - min(ys) > 1.5 * (max(xs) - min(xs)) * aspect
    return "vertical" if script == "japanese" and tall else "ltr"


def _build(task: Task):
    from ocrllm.ocr.engines import ENGINES, PaddleEngine, PlacedEngine
    from ocrllm.ocr.mixed import AccurateEngine, MixedEngine
    from ocrllm.remote import RemoteReader

    if not task.remote and task.engine == "mixed":
        return MixedEngine()
    if not task.remote and task.engine == "accurate":
        return AccurateEngine()
    if not task.remote:
        return ENGINES[task.engine]()
    better = LANGUAGES[task.language] in ("latin", "japanese", "mixed")
    return PlacedEngine(RemoteReader(task.remote), PaddleEngine(6 if better else 5))


def _serve(pipe) -> None:
    from ocrllm.doubt import page_risks
    from ocrllm.highlights import ranges
    from ocrllm.ocr.blocks import blocks_of, sort_into
    from ocrllm.ocr.engines import PaddleEngine
    from ocrllm.ocr.images import load_page
    from ocrllm.ocr.ink import ink_of, letter_scale, word_marks
    from ocrllm.ocr.markers import Markers
    from ocrllm.ocr.scripts import line_script, main_script
    from ocrllm.ocr.straight import find_angle, turn
    from ocrllm.positions import word_boxes
    from ocrllm.remote import RemoteError

    name, engine = None, None
    level = PaddleEngine(5)
    try:
        while True:
            task = pipe.recv()
            try:
                wanted = (task.engine, task.remote, task.remote and task.language)
                if wanted != name:
                    if engine:
                        engine.close()
                    name, engine = None, None
                    engine = _build(task)
                    name = wanted
                script = LANGUAGES[task.language]
                image = load_page(task.file, task.number)
                angle = task.angle
                if angle is None:
                    angle = find_angle(image, level.loaded, script)
                image = turn(image, angle)
                aspect = image.width / image.height
                found = [x for x in engine.read(image, script) if x.text.strip()]
                markers = Markers(image)
                ink, scale = ink_of(image), letter_scale(found, aspect)
                if script == "mixed":
                    script = main_script([line.text for line in found])
                groups = sort_into(blocks_of(image), found, aspect, script)
                found = [line for _, own in groups for line in own]
                blocks = [
                    (index, kind) for index, (kind, own) in enumerate(groups) for _ in own
                ]
                risks = page_risks(found, script)
                lines = []
                for line, doubts, (block, kind) in zip(
                    found, risks, blocks, strict=True
                ):
                    own = line_script(line.text, script)
                    direction = _direction(line.polygon, own, aspect)
                    vertical = direction == "vertical"
                    marks = word_marks(
                        ink, line.polygon, line.text, own, vertical, scale
                    )
                    colours = []
                    if markers.any:
                        words = word_boxes(
                            line.text, line.text, line.polygon, own, vertical, marks
                        )
                        found_colours = [markers.colour(x["polygon"]) for x in words]
                        colours = ranges(line.text, found_colours, own)
                    lines.append(
                        {
                            "text": line.text,
                            "polygon": line.polygon,
                            "confidence": line.confidence,
                            "direction": direction,
                            "marks": marks,
                            "doubts": doubts,
                            "highlights": colours,
                            "block": block,
                            "kind": kind,
                        }
                    )
                pipe.send(("page", {"lines": lines, "angle": angle, "aspect": aspect}))
            except Exception as problem:
                known = isinstance(problem, RemoteError)
                text = str(problem) if known else f"{type(problem).__name__}: {problem}"
                pipe.send(("error", text[:500]))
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
        if self._engine in LARGE:
            self.close()

    def read(self, task: Task) -> dict:
        """Returns the lines, how far the page was turned, and its new shape."""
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

    def __init__(self, store, read, files: Path, report, make_way=lambda engine: None, remote=None):
        """make_way is called with the engine's name before each page.

        remote gives the connection to a helper outside this computer by its name.
        """
        self._store = store
        self._read = read
        self._files = files
        self._report = report
        self._make_way = make_way
        self._remote = remote
        self._wake = threading.Event()
        self._stopping = False
        self.paused = store.remembered("paused") == "yes"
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

    def _apply_rules(self, page: dict) -> None:
        """Makes the changes that were asked for before this page had been read."""
        for rule in self._store.rules(page["document_id"]):
            lines = [
                line | {"page": page["number"]}
                for line in self._store.lines(page["id"])
                if line["role"] == "text" and not line["edited"]
            ]
            places = [
                as_place(match)
                for match in find_in(lines, rule["find"])
                if match["exact"]
            ]
            known = {line["id"]: line["text"] for line in lines}
            texts = replacements(places, rule["replacement"], known.__getitem__)
            if texts:
                self._store.extend_change(rule["change_id"], texts)

    def read_page(self, page: dict) -> None:
        def report(status: str, **more: float) -> None:
            self._report(
                {
                    "type": "page",
                    "document": page["document_id"],
                    "number": page["number"],
                    "status": status,
                }
                | more
            )

        # A single page can be read in another way than its document.
        way = page["helper"]
        accurate = way == "accurate" or (way != "fast" and bool(page["accurate"]))
        outside = way in ("server", "cloud")
        engine = way if outside else choose_engine(page["language"], accurate)
        self._store.set_status(page["id"], "running", engine=engine)
        report("running")
        start = time.perf_counter()
        try:
            self._make_way(engine)
            task = Task(
                self._files / page["file"],
                page["number"],
                page["language"],
                engine,
                self._remote(engine) if outside else None,
                # Lines the user has corrected must stay where they are.
                page["angle"] if self._store.has_edits(page["id"]) else None,
            )
            result = self._read(task)
            self._store.set_shape(page["id"], result["angle"], result["aspect"])
            self._store.replace_lines(page["id"], result["lines"])
            self._store.settle_page_numbers(page["document_id"])
            self._apply_rules(page)
            seconds = time.perf_counter() - start
            self._store.set_status(page["id"], "done", seconds=seconds)
            shape = {"angle": result["angle"], "aspect": result["aspect"]}
            report("done", seconds=seconds, **shape)
        except Exception as problem:
            # The document may have been deleted while it was being read.
            self._store.set_status(page["id"], "failed", error=str(problem))
            report("failed")
