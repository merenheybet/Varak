"""Runs OCR in a separate process, so that its memory is freed when it ends."""

import itertools
import multiprocessing
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ocrllm.awake import Awake
from ocrllm.languages import LANGUAGES
from ocrllm.remote import Offline
from ocrllm.search import as_place, find_in, replacements

# The lock that the app holds in its folder while it reads pages on this computer.
READING = "reading.lock"
# Engines that need so much memory that no other large model fits beside them.
LARGE = {"accurate"}
# Each page on the way to a server keeps its picture in memory.
MOST_AT_ONCE = 8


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


def _build(task: Task, waiting):
    from ocrllm.ocr.engines import ENGINES
    from ocrllm.ocr.mixed import AccurateEngine, MixedEngine, OutsideEngine
    from ocrllm.remote import RemoteReader

    if not task.remote and task.engine == "mixed":
        return MixedEngine()
    if not task.remote and task.engine == "accurate":
        return AccurateEngine()
    if not task.remote:
        return ENGINES[task.engine]()
    return OutsideEngine(
        lambda name: RemoteReader(task.remote, name, waiting=waiting)
    )


def _read(task: Task, engine, level) -> dict:
    """Reads one page and works out everything that is stored with it."""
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
    return {"lines": lines, "angle": angle, "aspect": aspect}


def _serve(pipe) -> None:
    """Answers tasks until the pipe is closed. Each comes with a key for its answer.

    Pages for another computer are read side by side, because most of their time is
    waiting. Everything that is done here still happens one after the other.
    """
    from ocrllm.ocr.engines import PaddleEngine
    from ocrllm.remote import RemoteError

    busy, sending = threading.Lock(), threading.Lock()
    name, engine = None, None
    level = PaddleEngine(5)
    threads: list[threading.Thread] = []

    @contextmanager
    def waiting():
        busy.release()
        try:
            yield
        finally:
            busy.acquire()

    def work(key: int, task: Task, own) -> None:
        with busy:
            try:
                answer = key, "page", _read(task, own, level)
            except Exception as problem:
                known = isinstance(problem, RemoteError)
                text = str(problem) if known else f"{type(problem).__name__}: {problem}"
                kind = "offline" if isinstance(problem, Offline) else "error"
                answer = key, kind, text[:500]
        with sending:
            pipe.send(answer)

    def settle() -> None:
        while threads:
            threads.pop().join()

    try:
        while True:
            message = pipe.recv()
            if message is None:
                break
            key, task = message
            wanted = (task.engine, task.remote)
            if wanted != name:
                settle()
                if engine:
                    engine.close()
                name, engine = None, None
                try:
                    engine = _build(task, waiting)
                except Exception as problem:
                    with sending:
                        text = f"{type(problem).__name__}: {problem}"
                        pipe.send((key, "error", text[:500]))
                    continue
                name = wanted
            if task.remote:
                threads[:] = [x for x in threads if x.is_alive()]
                threads.append(threading.Thread(target=work, args=(key, task, engine)))
                threads[-1].daemon = True
                threads[-1].start()
            else:
                work(key, task, engine)
    except (EOFError, OSError, KeyboardInterrupt):
        pass
    finally:
        if engine:
            engine.close()


class OcrProcess:
    """Starts when needed and ends after a quiet period."""

    def __init__(self, idle_seconds: float = 20):
        self._idle = idle_seconds
        self._context = multiprocessing.get_context("spawn")
        # Guards everything below, and tells when the last page is finished.
        self._quiet = threading.Condition()
        self._waiting: dict[int, Future] = {}
        self._keys = itertools.count()
        self._process = None
        self._pipe = None
        self._timer: threading.Timer | None = None
        self._engine = ""

    def close_large(self) -> None:
        """Ends the process if it holds a large model."""
        if self._engine in LARGE:
            self.close()

    def read(self, task: Task) -> dict:
        """Returns the lines, how far the page was turned, and its new shape.

        Several threads can wait for a page at the same time.
        """
        answer: Future = Future()
        with self._quiet:
            if self._timer:
                self._timer.cancel()
            if self._process is None or not self._process.is_alive():
                self._stop()
                self._start()
            self._engine = task.engine
            key = next(self._keys)
            self._waiting[key] = answer
            try:
                self._pipe.send((key, task))
            except OSError as problem:
                self._waiting.pop(key, None)
                self._stop()
                raise RuntimeError("the OCR process stopped unexpectedly") from problem
        try:
            kind, value = answer.result()
        finally:
            with self._quiet:
                self._waiting.pop(key, None)
                if not self._waiting:
                    self._timer = threading.Timer(self._idle, self._close_if_quiet)
                    self._timer.daemon = True
                    self._timer.start()
                    self._quiet.notify_all()
        if kind == "offline":
            raise Offline(value)
        if kind == "error":
            raise RuntimeError(value)
        return value

    def _listen(self, pipe) -> None:
        """Hands answers to those who wait for them, until the process ends."""
        try:
            while True:
                key, kind, value = pipe.recv()
                with self._quiet:
                    answer = self._waiting.get(key)
                if answer:
                    answer.set_result((kind, value))
        except (EOFError, OSError):
            pass
        with self._quiet:
            if self._pipe is pipe:
                lost = "the OCR process stopped unexpectedly"
                for answer in self._waiting.values():
                    if not answer.done():
                        answer.set_result(("error", lost))

    def _close_if_quiet(self) -> None:
        with self._quiet:
            if not self._waiting:
                self._stop()

    def _start(self) -> None:
        self._pipe, other = self._context.Pipe()
        self._process = self._context.Process(target=_serve, args=(other,), daemon=True)
        self._process.start()
        # Only the child may hold this end, or it would never notice that we are gone.
        other.close()
        threading.Thread(target=self._listen, args=(self._pipe,), daemon=True).start()

    def _stop(self) -> None:
        pipe, process = self._pipe, self._process
        self._process = self._pipe = None
        self._engine = ""
        if process:
            # The process leaves on this. Closing the pipe would not reach it, while
            # another thread is still listening on it.
            try:
                pipe.send(None)
            except OSError:
                pass
            process.join(15)
            if process.is_alive():
                process.terminate()
                process.join(5)
            pipe.close()

    def close(self) -> None:
        """Lets pages finish that are being read, and ends the process."""
        with self._quiet:
            self._quiet.wait_for(lambda: not self._waiting, timeout=600)
            if self._timer:
                self._timer.cancel()
            self._stop()


class Queue:
    """Reads the pages in order and reports every step.

    On this computer that is one at a time. A server can be given several.
    """

    def __init__(self, store, read, files: Path, report, make_way=lambda engine: None, remote=None, at_once=lambda name: 1, busy=None, may_read=lambda: True):
        """make_way is called with the engine's name before each page.

        remote gives the connection to a helper outside this computer by its name,
        and at_once how many pages it wants at the same time. busy is a lock that is held
        while there are pages to read here, and may_read is asked before each of them.
        """
        self._store = store
        self._read = read
        self._files = files
        self._report = report
        self._make_way = make_way
        self._remote = remote
        self._at_once = at_once
        self._busy = busy
        self._may_read = may_read
        self._pool = ThreadPoolExecutor(MOST_AT_ONCE)
        self._running: set[Future] = set()
        # Page numbers of a document are settled by one page at a time.
        self._storing = threading.Lock()
        self._finished = 0.0
        self._wake = threading.Event()
        self._stopping = False
        # Rests after each page, so that the computer stays cooler and quieter.
        self.gentle = store.remembered("gentle") == "yes"
        self._awake = Awake()
        self.paused = store.remembered("paused") == "yes"
        # Why reading has paused by itself, if it has.
        self.reason: str | None = None
        self.viewed: tuple[str, int] | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()

    def join(self) -> None:
        """Waits until nothing is written to the library any more."""
        self._thread.join(30)
        self._pool.shutdown()

    def pause(self, now: bool, reason: str | None = None) -> None:
        """Remembers the pause, so that it outlasts the app."""
        self.paused, self.reason = now, reason
        self._store.remember("paused", "yes" if now else "no")
        self._report({"type": "queue"})
        self.wake()

    def _run(self) -> None:
        while not self._stopping:
            page = None if self.paused else self._store.next_page(self.viewed)
            self._awake.set(page is not None or any(not x.done() for x in self._running))
            outside = page is not None and page["helper"] in ("server", "cloud")
            if self._busy and page and not outside:
                self._busy.take()
            elif self._busy:
                self._busy.give()
            if page is None or not (outside or self._may_read()):
                self._wake.wait(1)
                self._wake.clear()
                continue
            most = min(MOST_AT_ONCE, self._at_once(page["helper"])) if outside else 1
            # A page for this computer waits until the others are back, and so do pages
            # for the server while it has enough to do.
            if self._running and (not outside or len(self._running) >= most):
                self._running = wait(self._running, 1, FIRST_COMPLETED).not_done
                continue
            engine = self._claim(page)
            if most > 1:
                self._running.add(self._pool.submit(self._work, page, engine))
            else:
                start = time.monotonic()
                self._work(page, engine)
                if self.gentle and not outside:
                    self._rest(time.monotonic() - start)
        self._awake.set(False)
        if self._busy:
            self._busy.give()

    def _rest(self, worked: float) -> None:
        """Half as long as the page took. Stopping and pausing end it."""
        until = time.monotonic() + min(20, worked / 2)
        while self.gentle and not self.paused and not self._stopping:
            left = until - time.monotonic()
            if left <= 0:
                return
            self._wake.wait(left)
            self._wake.clear()

    def set_gentle(self, now: bool) -> None:
        self.gentle = now
        self._store.remember("gentle", "yes" if now else "no")
        self._report({"type": "queue"})
        self.wake()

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

    def _tell(self, page: dict, status: str, **more: float) -> None:
        self._report(
            {
                "type": "page",
                "document": page["document_id"],
                "number": page["number"],
                "status": status,
            }
            | more
        )

    def _claim(self, page: dict) -> str:
        """Decides who reads the page, and takes it out of the queue."""
        # A single page can be read in another way than its document.
        way = page["helper"]
        accurate = way == "accurate" or (way != "fast" and bool(page["accurate"]))
        outside = way in ("server", "cloud")
        engine = way if outside else choose_engine(page["language"], accurate)
        self._store.set_status(page["id"], "running", engine=engine)
        self._tell(page, "running")
        return engine

    def _work(self, page: dict, engine: str) -> None:
        start = time.perf_counter()
        outside = engine in ("server", "cloud")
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
            with self._storing:
                self._store.set_shape(page["id"], result["angle"], result["aspect"])
                self._store.replace_lines(page["id"], result["lines"])
                self._store.settle_page_numbers(page["document_id"])
                self._apply_rules(page)
                # With several pages on the way, only the time since the last one
                # tells how long the rest will take.
                now = time.perf_counter()
                seconds = now - max(start, self._finished)
                self._finished = now
            self._store.set_status(page["id"], "done", seconds=seconds)
            shape = {"angle": result["angle"], "aspect": result["aspect"]}
            self._tell(page, "done", seconds=seconds, **shape)
        except Offline as problem:
            # The other pages would fail as well, so this one waits with them.
            self._store.set_status(page["id"], "queued")
            self._tell(page, "queued")
            self.pause(True, str(problem))
        except Exception as problem:
            # The document may have been deleted while it was being read.
            self._store.set_status(page["id"], "failed", error=str(problem))
            self._tell(page, "failed")
