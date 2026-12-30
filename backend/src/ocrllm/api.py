"""The local API. The frontend knows nothing about the backend except this."""

import asyncio
import json
import os
import secrets
import shutil
import threading
import time
from contextlib import asynccontextmanager
from functools import partial
from itertools import groupby
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pypdf.errors import PyPdfError

from ocrllm import export, schemas
from ocrllm.assistant import Assistant
from ocrllm.backup import Backups
from ocrllm.doubt import current_risks, level, origins
from ocrllm.models import Models
from ocrllm.ocr.images import load_page, page_aspects, unlock
from ocrllm.ocr.scripts import line_script, main_script
from ocrllm.ocr.straight import turn
from ocrllm.paragraphs import joins_next, keeps_hyphen
from ocrllm.positions import pieces, word_boxes
from ocrllm.remote import RemoteError, connect
from ocrllm.search import find_in, replacements
from ocrllm.searchable import searchable
from ocrllm.sections import sections
from ocrllm.settings import Settings
from ocrllm.store import Conflict, Missing, Store
from ocrllm.worker import LANGUAGES, OcrProcess, Queue

FILE_TYPES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
IMAGE_WIDTHS = (300, 1200, 2400)
CACHE_BYTES = 500_000_000
# Where the desktop window loads the interface from, on macOS and on Windows.
# The Mac window shows the interface under this address. On Windows, the interface has the
# address of the backend itself, so nothing has to be allowed there.
WINDOW_ORIGINS = ["app://ocrllm"]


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


def _page_image(
    source: Path, number: int, width: int, folder: Path, angle: float = 0
) -> Path:
    turned = f"-{angle:g}" if angle else ""
    target = folder / f"{number}-{width}{turned}.jpg"
    if target.exists():
        os.utime(target)
        return target
    image = turn(load_page(source, number), angle)
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)))
    folder.mkdir(parents=True, exist_ok=True)
    unfinished = folder / f"{number}-{width}{turned}-{threading.get_ident()}.partial"
    image.save(unfinished, "JPEG", quality=85)
    unfinished.replace(target)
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


def _page_script(language: str, lines: list[dict]) -> str:
    script = LANGUAGES[language]
    if script == "mixed":
        return main_script([line["original"] for line in lines])
    return script


def _risks(line: dict, script: str) -> list[float]:
    """How doubtful each word of the line is now, after all corrections."""
    own = line_script(line["original"], script)
    return current_risks(line["text"], line["original"], line["doubts"], own)


def _full_page(page: dict, lines: list[dict], script: str, occurs) -> dict:
    result = []
    for index, line in enumerate(lines):
        after = (x["text"] for x in lines[index + 1 :] if x["role"] == "text")
        following = next(after, "")
        vertical = line["direction"] == "vertical"
        words = word_boxes(
            line["text"],
            line["original"],
            line["polygon"],
            line_script(line["original"], script),
            vertical,
            line["marks"],
        )
        if line["role"] == "text":
            for word, risk in zip(words, _risks(line, script), strict=True):
                word["doubt"] = level(risk)
        joins = joins_next(line["text"], following)
        keeps = joins and keeps_hyphen(line["text"], following, occurs)
        result.append(
            line | {"words": words, "joins_next": joins, "keeps_hyphen": keeps}
        )
    return page | {"lines": result, "sections": sections(result, page["aspect"])}


def _pages_at_once(settings: Settings):
    """Asks a server how many pages it wants at once, but not before every page."""
    known: dict[tuple, tuple[float, int]] = {}

    def ask(name: str) -> int:
        if name != "server":
            # Cloud services count and limit requests, so they get one after the other.
            return 1
        config = settings.private(name)
        key = config["url"], config["key"]
        until, count = known.get(key, (0.0, 1))
        if time.monotonic() > until:
            try:
                server = connect(config)
                try:
                    together = server.pages_at_once()
                finally:
                    server.close()
                # While the server reads some pages, the next ones are made ready.
                count = 2 * together if together > 1 else 1
            except (RemoteError, KeyError, ValueError, TypeError):
                count = 1
            known[key] = time.monotonic() + 60, count
        return count

    return ask


def create_app(data: Path, token: str, read=None, models=None, keys=None) -> FastAPI:
    """read, models and keys can replace OCR, language models and keychain, for tests."""
    files, cache = data / "files", data / "cache"
    files.mkdir(parents=True, exist_ok=True)
    store = Store(data / "ocrllm.db")
    events = Events()
    process = None if read else OcrProcess()
    # Only one large model is loaded at a time: OCR and chat make room for each other.
    settings = Settings(data / "settings.json", keys)
    make_room = process.close_large if process else lambda: None
    models = models or Models(settings, make_room)
    queue = Queue(
        store, read or process.read, files, events.send, make_way=models.make_way, remote=settings.private, at_once=_pages_at_once(settings)
    )
    assistant = Assistant(store, models.helper, files, events.send)
    backups = Backups(data / "backups", store)

    @asynccontextmanager
    async def lifespan(_):
        # Documents that were read by an earlier version of the app.
        for document in store.documents():
            store.settle_page_numbers(document["id"])
        queue.start()
        assistant.start()
        backups.start()
        yield
        events.close()
        queue.stop()
        assistant.stop()
        backups.stop()
        await asyncio.to_thread(models.close)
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
        local = ("127.0.0.1", "localhost", "ocrllm")
        origin_host = (origin or "").split("://")[-1].rsplit(":", 1)[0]
        if host not in local or (origin and origin_host not in local):
            return JSONResponse({"detail": "not allowed"}, 403)
        given = request.headers.get("authorization", "")
        if not secrets.compare_digest(given.encode(), f"Bearer {token}".encode()):
            return JSONResponse({"detail": "wrong or missing token"}, 401)
        return await call_next(request)

    # Added last, so that it runs first: browsers ask for permission without the token.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=WINDOW_ORIGINS,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )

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
        accurate: Annotated[bool, Form()] = False,
        prepare: Annotated[bool, Form()] = False,
        reader: Annotated[schemas.Helper, Form()] = "local",
        password: Annotated[str, Form()] = "",
    ):
        """Answers 423 if a PDF needs a password, or another one than given."""
        if reader != "local" and not settings.public()[reader]["ready"]:
            raise HTTPException(422, "Please set up this helper in the settings first")
        name = Path(file.filename or "document").name
        suffix = Path(name).suffix.lower()
        if suffix not in FILE_TYPES:
            raise HTTPException(415, "Only PDF and image files can be opened")
        stored = files / f"{secrets.token_hex(16)}{suffix}"
        with stored.open("wb") as target:
            shutil.copyfileobj(file.file, target)
        try:
            if password:
                unlock(stored, password)
            pages = page_aspects(stored)
        except Exception as problem:
            stored.unlink()
            if "password" in str(problem).lower():
                wrong = "This is not the right password" if password else (
                    "This file is protected by a password"
                )
                raise HTTPException(423, wrong) from problem
            raise HTTPException(422, "This file is damaged") from problem
        key = store.add_document(
            name, stored.name, language, accurate, pages, prepare, reader
        )
        events.send({"type": "document", "document": key})
        queue.wake()
        return store.document(key)

    @api.get("/documents/{document}", response_model=schemas.Document)
    def get_document(document: str):
        return store.document(document)

    @api.patch("/documents/{document}", response_model=schemas.Document)
    def change_document(document: str, change: schemas.DocumentChange):
        store.set_prepare(document, change.prepare)
        events.send({"type": "document", "document": document})
        return store.document(document)

    @api.post("/documents/{document}/ocr", status_code=202)
    def read_all_again(document: str):
        """Reads every page again. Lines the user has edited are kept."""
        store.queue(document)
        events.send({"type": "document", "document": document})
        queue.wake()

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
        page = store.page(document, number)
        lines = store.lines(page["id"])
        marked: dict[int, list] = {}
        for item in store.page_highlights(page["id"]):
            marked.setdefault(item["line_id"], []).append(item)
        lines = [line | {"highlights": marked.get(line["id"], [])} for line in lines]
        script = _page_script(store.document(document)["language"], lines)
        return _full_page(page, lines, script, partial(store.occurs, document))

    @api.get(
        "/documents/{document}/pages/{number}/image",
        response_class=Response,
        responses={200: {"content": {"image/jpeg": {}}}},
    )
    def get_image(
        document: str, number: int, width: Annotated[int, Query(ge=1, le=4000)] = 1200
    ):
        """The page as a picture, at the nearest size that is large enough."""
        angle = store.page(document, number)["angle"]
        size = next((w for w in IMAGE_WIDTHS if w >= width), IMAGE_WIDTHS[-1])
        source = files / store.document(document)["file"]
        image = _page_image(source, number, size, cache / document, angle)
        content = image.read_bytes()
        _trim(cache, CACHE_BYTES)
        return Response(
            content, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"}
        )

    @api.get(
        "/documents/{document}/export",
        response_class=Response,
        responses={200: {"content": {"application/octet-stream": {}}}},
    )
    def export_document(
        document: str,
        format: schemas.ExportFormat,
        first: Annotated[int, Query(ge=1)] = 1,
        last: Annotated[int | None, Query(ge=1)] = None,
        breaks: bool = True,
        by_line: bool = False,
        edges: bool = False,
        marks: bool = True,
    ):
        """The corrected text as a file. Pages that are not read yet have no text.

        breaks keeps the pages apart, by_line the lines, and edges the headers and
        footers of the pages. These do not concern PDFs. marks adds highlights and
        notes to Word files and PDFs.
        """
        info = store.document(document)
        chosen = [
            page
            for page in info["pages"]
            if first <= page["number"] <= (last or page["number"])
        ]
        if not chosen:
            raise HTTPException(422, "This document has no such pages")

        def full(number: int) -> dict:
            return get_page(document, number)

        if format == "pdf":
            try:
                content = searchable(
                    files / info["file"], chosen, lambda n: full(n)["lines"], marks
                )
            except (PyPdfError, ValueError, KeyError, TypeError) as problem:
                reason = "This PDF cannot be changed. Please export the text instead"
                raise HTTPException(422, reason) from problem
        else:
            write = {
                "docx": export.word,
                "md": export.markdown,
                "txt": export.plain,
            }[format]
            sheets = [
                export.sheet(full(page["number"]), by_line, edges, marks)
                for page in chosen
                if page["status"] == "done"
            ]
            if not any(sheet.passages for sheet in sheets):
                raise HTTPException(422, "None of these pages has been read yet")
            content = write(sheets, breaks, by_line)
            if isinstance(content, str):
                content = content.encode()
        return Response(content, media_type="application/octet-stream")

    @api.patch(
        "/documents/{document}/pages/{number}/sections/{block}",
        response_model=schemas.Page,
    )
    def change_section(
        document: str, number: int, block: int, change: schemas.SectionChange
    ):
        """Corrects what a section is, such as a heading that was taken for text."""
        store.set_kind(store.page(document, number)["id"], block, change.kind)
        return get_page(document, number)

    @api.post("/documents/{document}/pages/{number}/ocr", status_code=202)
    def read_page_again(
        document: str, number: int, choice: schemas.ReadAgain | None = None
    ):
        """Reads the page again. Lines the user has edited are kept."""
        store.page(document, number)
        reader = choice.reader if choice else None
        if reader in ("server", "cloud") and not settings.public()[reader]["ready"]:
            raise HTTPException(422, "Please set up this helper in the settings first")
        store.queue(document, number, reader)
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
        return {"paused": queue.paused, "reason": queue.reason, "gentle": queue.gentle}

    @api.put("/queue", response_model=schemas.QueueState)
    def set_queue(state: schemas.QueueState):
        if state.gentle is not None:
            queue.set_gentle(state.gentle)
        if state.paused != queue.paused:
            queue.pause(state.paused)
        return get_queue()

    # Backups

    @api.get("/backups", response_model=list[schemas.Backup])
    def list_backups():
        return backups.list()

    @api.post("/backups/{name}/restore", status_code=204)
    def restore_backup(name: str):
        """Goes back to an earlier state. The present one is copied first."""
        try:
            backups.restore(name)
        except FileNotFoundError:
            raise HTTPException(404, "backup not found") from None
        # Scans are not part of a backup, so those deleted since then stay deleted.
        for document in store.documents():
            if not (files / store.document(document["id"])["file"]).is_file():
                store.delete_document(document["id"])
        queue.wake()
        events.send({"type": "document"})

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

    @api.get("/documents/{document}/doubts", response_model=list[schemas.Doubt])
    def doubts(document: str, least: Annotated[int, Query(ge=1, le=3)] = 2):
        """The words that may have been misread, in reading order."""
        language = store.document(document)["language"]
        pages = groupby(store.document_lines(document), key=lambda x: x["page"])
        found = []
        for number, page in pages:
            lines = list(page)
            script = _page_script(language, lines)
            for line in lines:
                risks = line["doubts"]
                if line["role"] != "text" or not risks or level(max(risks)) < least:
                    continue
                words = pieces(line["text"], line_script(line["original"], script))
                for index, risk in enumerate(_risks(line, script)):
                    if level(risk) >= least:
                        text = line["text"][slice(*words[index])]
                        place = {"page": number, "line": line["id"], "word": index}
                        found.append(place | {"text": text})
        return found

    # Highlights

    @api.get(
        "/documents/{document}/highlights", response_model=list[schemas.HighlightInText]
    )
    def list_highlights(document: str):
        store.document(document)
        return store.highlights(document)

    @api.post(
        "/documents/{document}/highlights",
        response_model=schemas.HighlightAdded,
        status_code=201,
    )
    def add_highlight(document: str, new: schemas.NewHighlight):
        key = store.add_highlight(document, new.anchor.model_dump(), new.color, new.note)
        events.send({"type": "highlights", "document": document})
        return {"id": key, "page": get_page(document, store.highlight(key)["page"])}

    @api.patch("/highlights/{key}", response_model=schemas.Page)
    def change_highlight(key: int, change: schemas.HighlightChange):
        store.change_highlight(key, change.color, change.note)
        found = store.highlight(key)
        events.send({"type": "highlights", "document": found["document_id"]})
        return get_page(found["document_id"], found["page"])

    @api.delete("/highlights/{key}", response_model=schemas.Page)
    def delete_highlight(key: int):
        found = store.highlight(key)
        store.delete_highlight(key)
        events.send({"type": "highlights", "document": found["document_id"]})
        return get_page(found["document_id"], found["page"])

    @api.post("/lines/{line}/confirm", response_model=schemas.Page)
    def confirm(line: int, choice: schemas.Confirm):
        """Notes that the user has checked this word and found it right."""
        found = store.line(line)
        document = found["document_id"]
        lines = store.lines(found["page_id"])
        script = _page_script(store.document(document)["language"], lines)
        own = line_script(found["original"], script)
        words = [found["text"][a:b] for a, b in pieces(found["text"], own)]
        if choice.word >= len(words) or words[choice.word] != choice.text:
            raise Conflict("the text has changed in the meantime")
        origin = origins(found["text"], found["original"], own)[choice.word]
        if found["doubts"] and origin is not None and origin < len(found["doubts"]):
            found["doubts"][origin] = 0.0
            store.set_doubts(line, found["doubts"])
        events.send({"type": "doubts", "document": document})
        return get_page(document, found["page"])

    @api.get("/lines/{line}/history", response_model=list[schemas.Version])
    def line_history(line: int):
        store.line(line)
        return store.history(line)

    @api.post("/documents/{document}/search", response_model=list[schemas.Match])
    def search(document: str, request: schemas.Search):
        store.document(document)
        return find_in(store.text_lines(document), request.query)

    @api.post("/documents/{document}/replace", response_model=schemas.Changed)
    def replace(document: str, request: schemas.Replace):
        """Changes the chosen places as one step, which one undo reverts."""
        store.document(document)
        places = [place.model_dump() for place in request.places]
        texts = replacements(
            places, request.replacement, lambda line: store.line(line)["text"]
        )
        label = f"Replace with “{request.replacement}”"
        later = (request.later, request.replacement) if request.later else None
        change = store.change(document, texts, "user", label, later)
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
        return change or {"label": None}

    # Chat and comments

    @api.get("/documents/{document}/messages", response_model=list[schemas.Message])
    def list_messages(document: str):
        store.document(document)
        return store.messages(document)

    @api.post(
        "/documents/{document}/messages",
        response_model=schemas.Message,
        status_code=202,
    )
    def ask(document: str, request: schemas.Ask):
        """The answer arrives as another message. An event tells when."""
        anchor = request.anchor.model_dump() if request.anchor else None
        return assistant.ask(
            document,
            request.text.strip(),
            request.page,
            anchor,
            request.auto_apply,
            request.helper,
        )

    @api.delete("/documents/{document}/messages", status_code=204)
    def clear_messages(document: str):
        store.clear_messages(document)
        events.send({"type": "message", "document": document})

    @api.post("/messages/{message}/apply", response_model=schemas.Message)
    def apply_message(message: int, chosen: schemas.Chosen):
        return assistant.apply(message, chosen.matches, chosen.later)

    @api.post("/messages/{message}/reject", response_model=schemas.Message)
    def reject_message(message: int):
        return assistant.reject(message)

    @api.post("/assistant/prepare", status_code=202)
    def prepare_assistant():
        """Loads the chat model, so that the first answer comes quickly."""
        threading.Thread(target=models.prepare, daemon=True).start()

    @api.get("/assistant", response_model=schemas.AssistantState)
    def get_assistant():
        return models.state()

    # Helpers outside this computer

    @api.get("/settings", response_model=schemas.Settings)
    def get_settings():
        return settings.public()

    def _save(name: str, change) -> dict:
        values = change.model_dump()
        key = values.pop("key")
        try:
            settings.update(name, values, key)
        except ValueError as problem:
            raise HTTPException(422, str(problem)) from problem
        return settings.public()

    @api.put("/settings/{name}", response_model=schemas.Settings)
    def set_helper(name: Literal["server", "cloud"], change: schemas.ServerChange):
        return _save(name, change)

    @api.post("/settings/{name}/test", response_model=schemas.TestResult)
    def test_settings(name: Literal["server", "cloud"]):
        """Tries to connect. Sends no document content."""
        try:
            helper = connect(settings.private(name))
            try:
                found = helper.models()
            finally:
                helper.close()
        except RemoteError as problem:
            return {"ok": False, "message": str(problem)}
        return {"ok": True, "message": "Connected", "models": found}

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
