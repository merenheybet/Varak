"""The local API. The frontend knows nothing about the backend except this."""

import asyncio
import json
import os
import secrets
import shutil
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, FastAPI, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse

from ocrllm import schemas
from ocrllm.ocr.images import load_page, page_count
from ocrllm.paragraphs import group, joins_next
from ocrllm.positions import word_boxes
from ocrllm.search import find
from ocrllm.store import Conflict, Missing, Store
from ocrllm.worker import LANGUAGES, OcrProcess, Queue

FILE_TYPES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
IMAGE_WIDTHS = (300, 1200, 2400)
CACHE_BYTES = 500_000_000


class Events:
    """Hands messages from any thread to every open stream."""

    def __init__(self):
        self._streams: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()
        self.closed = False

    def send(self, message: dict | None) -> None:
        with self._lock:
            for loop, queue in self._streams:
                loop.call_soon_threadsafe(queue.put_nowait, message)

    def close(self) -> None:
        self.closed = True
        self.send(None)

    async def stream(self):
        entry = (asyncio.get_running_loop(), asyncio.Queue())
        with self._lock:
            self._streams.add(entry)
        try:
            yield ": connected\n\n"
            while not self.closed:
                try:
                    message = await asyncio.wait_for(entry[1].get(), 15)
                except TimeoutError:
                    yield ": still here\n\n"
                    continue
                if message is None:
                    return
                yield f"data: {json.dumps(message)}\n\n"
        finally:
            with self._lock:
                self._streams.discard(entry)


def _page_image(source: Path, number: int, width: int, folder: Path) -> Path:
    target = folder / f"{number}-{width}.jpg"
    if target.exists():
        os.utime(target)
        return target
    image = load_page(source, number)
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)))
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{number}-{width}-{threading.get_ident()}.partial"
    image.save(partial, "JPEG", quality=85)
    partial.replace(target)
    return target


def _trim(cache: Path, limit: int) -> None:
    """Removes the page images that were not used for the longest time."""
    files = sorted(
        ((f.stat().st_mtime, f.stat().st_size, f) for f in cache.rglob("*.jpg")),
        reverse=True,
    )
    total = 0
    for _, size, file in files:
        total += size
        if total > limit:
            file.unlink(missing_ok=True)


def _full_page(page: dict, lines: list[dict], script: str) -> dict:
    result = []
    for index, line in enumerate(lines):
        following = lines[index + 1]["text"] if index + 1 < len(lines) else ""
        vertical = line["direction"] == "vertical"
        words = word_boxes(
            line["text"], line["original"], line["polygon"], script, vertical
        )
        joins = joins_next(line["text"], following)
        result.append(line | {"words": words, "joins_next": joins})
    return page | {"lines": result, "paragraphs": group(lines)}


def create_app(data: Path, token: str, read=None) -> FastAPI:
    """read can replace the OCR process, for tests."""
    files, cache = data / "files", data / "cache"
    files.mkdir(parents=True, exist_ok=True)
    store = Store(data / "ocrllm.db")
    events = Events()
    process = None if read else OcrProcess()
    queue = Queue(store, read or process.read, files, events.send)

    @asynccontextmanager
    async def lifespan(_):
        queue.start()
        yield
        events.close()
        queue.stop()
        if process:
            await asyncio.to_thread(process.close)

    app = FastAPI(title="OCRLLM", version="1", lifespan=lifespan)
    app.state.events = events
    api = APIRouter(prefix="/api/v1")

    @app.middleware("http")
    async def check_access(request: Request, call_next):
        # The host check stops websites that point their own name at this computer.
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        origin = request.headers.get("origin")
        local = ("127.0.0.1", "localhost", "tauri.localhost")
        origin_host = (origin or "").split("://")[-1].rsplit(":", 1)[0]
        if host not in local or (origin and origin_host not in local):
            return JSONResponse({"detail": "not allowed"}, 403)
        given = request.headers.get("authorization", "")
        if not secrets.compare_digest(given.encode(), f"Bearer {token}".encode()):
            return JSONResponse({"detail": "wrong or missing token"}, 401)
        return await call_next(request)

    @app.exception_handler(Missing)
    async def missing(_, problem):
        return JSONResponse({"detail": str(problem)}, 404)

    @app.exception_handler(Conflict)
    async def conflict(_, problem):
        return JSONResponse({"detail": str(problem)}, 409)

    # Documents

    @api.get("/documents", response_model=list[schemas.Document])
    def list_documents():
        return store.documents()

    @api.post("/documents", response_model=schemas.Document, status_code=201)
    def add_document(
        file: UploadFile,
        language: Annotated[schemas.Language, Form()],
        handwritten: Annotated[bool, Form()] = False,
    ):
        name = Path(file.filename or "document").name
        suffix = Path(name).suffix.lower()
        if suffix not in FILE_TYPES:
            raise HTTPException(415, "Only PDF and image files can be opened")
        stored = files / f"{secrets.token_hex(16)}{suffix}"
        with stored.open("wb") as target:
            shutil.copyfileobj(file.file, target)
        try:
            pages = page_count(stored)
        except Exception as problem:
            stored.unlink()
            locked = "password" in str(problem).lower()
            reason = "is protected by a password" if locked else "is damaged"
            raise HTTPException(422, f"This file {reason}") from problem
        key = store.add_document(name, stored.name, language, handwritten, pages)
        events.send({"type": "document", "document": key})
        queue.wake()
        return store.document(key)

    @api.get("/documents/{document}", response_model=schemas.Document)
    def get_document(document: str):
        return store.document(document)

    @api.delete("/documents/{document}", status_code=204)
    def delete_document(document: str):
        file = files / store.document(document)["file"]
        store.delete_document(document)
        file.unlink(missing_ok=True)
        shutil.rmtree(cache / document, ignore_errors=True)
        events.send({"type": "document", "document": document})

    # Pages

    @api.get("/documents/{document}/pages/{number}", response_model=schemas.Page)
    def get_page(document: str, number: int):
        script = LANGUAGES[store.document(document)["language"]]
        page = store.page(document, number)
        return _full_page(page, store.lines(page["id"]), script)

    @api.get(
        "/documents/{document}/pages/{number}/image",
        response_class=Response,
        responses={200: {"content": {"image/jpeg": {}}}},
    )
    def get_image(
        document: str, number: int, width: Annotated[int, Query(ge=1, le=4000)] = 1200
    ):
        """The page as a picture, at the nearest size that is large enough."""
        store.page(document, number)
        size = next((w for w in IMAGE_WIDTHS if w >= width), IMAGE_WIDTHS[-1])
        source = files / store.document(document)["file"]
        image = _page_image(source, number, size, cache / document)
        content = image.read_bytes()
        _trim(cache, CACHE_BYTES)
        return Response(
            content, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"}
        )

    @api.post("/documents/{document}/pages/{number}/ocr", status_code=202)
    def read_page_again(document: str, number: int):
        """Reads the page again. Lines the user has edited are kept."""
        store.page(document, number)
        store.queue(document, number)
        events.send(
            {"type": "page", "document": document, "number": number, "status": "queued"}
        )
        queue.wake()

    @api.post("/documents/{document}/cancel", status_code=204)
    def cancel(document: str):
        store.document(document)
        store.cancel(document)
        events.send({"type": "document", "document": document})

    # Queue

    @api.get("/queue", response_model=schemas.QueueState)
    def get_queue():
        return {"paused": queue.paused}

    @api.put("/queue", response_model=schemas.QueueState)
    def set_queue(state: schemas.QueueState):
        queue.paused = state.paused
        queue.wake()
        events.send({"type": "queue"})
        return state

    @api.put("/viewed", status_code=204)
    def set_viewed(viewed: schemas.Viewed):
        """Tells the queue which page the user is looking at."""
        queue.viewed = (viewed.document, viewed.number)

    # Text

    @api.patch("/lines/{line}", response_model=schemas.Page)
    def edit_line(line: int, edit: schemas.LineText):
        """Returns the whole page, since a change can affect its paragraphs."""
        found = store.line(line)
        text = " ".join(edit.text.split())
        store.change(
            found["document_id"], {line: (edit.expected, text)}, "user", "Edit"
        )
        return get_page(found["document_id"], found["page"])

    @api.get("/lines/{line}/history", response_model=list[schemas.Version])
    def line_history(line: int):
        store.line(line)
        return store.history(line)

    @api.post("/documents/{document}/search", response_model=list[schemas.Match])
    def search(document: str, request: schemas.Search):
        store.document(document)
        return [
            {
                "line": line["id"],
                "page": line["page"],
                "start": match.start,
                "end": match.end,
                "exact": match.exact,
                "edited": line["edited"],
                "text": line["text"],
            }
            for line in store.document_lines(document)
            for match in find(line["text"], request.query)
        ]

    @api.post("/documents/{document}/replace", response_model=schemas.Changed)
    def replace(document: str, request: schemas.Replace):
        """Changes the chosen places as one step, which one undo reverts."""
        store.document(document)
        by_line: dict[int, list[schemas.Place]] = {}
        for place in request.places:
            by_line.setdefault(place.line, []).append(place)
        texts = {}
        for key, places in by_line.items():
            old = text = store.line(key)["text"]
            limit = len(old)
            for place in sorted(places, key=lambda p: p.start, reverse=True):
                if not 0 <= place.start < place.end <= limit:
                    raise Conflict("two of these places overlap, or do not exist")
                if old[place.start : place.end] != place.found:
                    raise Conflict("the text has changed in the meantime")
                text = text[: place.start] + request.replacement + text[place.end :]
                limit = place.start
            texts[key] = (old, text)
        label = f"Replace with “{request.replacement}”"
        change = store.change(document, texts, "user", label)
        events.send({"type": "document", "document": document})
        return {"change": change, "lines": len(texts) if change else 0}

    @api.post("/documents/{document}/undo", response_model=schemas.Step)
    def undo(document: str):
        return _step(document, back=True)

    @api.post("/documents/{document}/redo", response_model=schemas.Step)
    def redo(document: str):
        return _step(document, back=False)

    def _step(document: str, back: bool) -> dict:
        change = store.step(document, back)
        if change:
            events.send({"type": "document", "document": document})
        return {"label": change["label"] if change else None}

    @api.get(
        "/events",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {}}, "model": schemas.Event}},
    )
    async def listen():
        """Server-sent events. Each one holds an Event as JSON."""
        return StreamingResponse(events.stream(), media_type="text/event-stream")

    app.include_router(api)
    return app
