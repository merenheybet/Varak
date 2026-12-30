"""All documents and their history, in one SQLite file."""

import itertools
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ocrllm.highlights import moved
from ocrllm.roles import mark, offset, printed_number, stuck_number
from ocrllm.search import Conflict

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, file TEXT NOT NULL,
  language TEXT NOT NULL, accurate INTEGER NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pages (
  id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
  number INTEGER NOT NULL, aspect REAL NOT NULL, status TEXT NOT NULL DEFAULT 'queued', error TEXT,
  engine TEXT, seconds REAL, UNIQUE (document_id, number)
);
CREATE TABLE IF NOT EXISTS lines (
  id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES pages ON DELETE CASCADE,
  place REAL NOT NULL, polygon TEXT NOT NULL, direction TEXT NOT NULL,
  original TEXT NOT NULL, text TEXT NOT NULL, confidence REAL,
  edited INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS lines_page ON lines (page_id, place);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
  source TEXT NOT NULL, label TEXT NOT NULL, created REAL NOT NULL,
  undone INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS versions (
  id INTEGER PRIMARY KEY, change_id INTEGER NOT NULL REFERENCES changes ON DELETE CASCADE,
  line_id INTEGER NOT NULL REFERENCES lines ON DELETE CASCADE,
  before TEXT NOT NULL, after TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS highlights (
  id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES pages ON DELETE CASCADE,
  line_id INTEGER REFERENCES lines ON DELETE SET NULL,
  start INTEGER NOT NULL, "end" INTEGER NOT NULL, color TEXT NOT NULL, note TEXT NOT NULL,
  source TEXT NOT NULL, quote TEXT NOT NULL, polygon TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS highlights_line ON highlights (line_id);
CREATE INDEX IF NOT EXISTS highlights_page ON highlights (page_id);
CREATE TABLE IF NOT EXISTS state (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
  change_id INTEGER NOT NULL REFERENCES changes ON DELETE CASCADE,
  find TEXT NOT NULL, replacement TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
  role TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL,
  line_id INTEGER REFERENCES lines ON DELETE SET NULL,
  start INTEGER, "end" INTEGER, quote TEXT, proposal TEXT, created REAL NOT NULL
);
"""


# Columns that later versions of the app have added.
_ADDED = {
    "documents": {
        "prepare": "INTEGER NOT NULL DEFAULT 0",
        "reader": "TEXT NOT NULL DEFAULT 'local'",
    },
    "pages": {"reader": "TEXT", "angle": "REAL NOT NULL DEFAULT 0"},
    "lines": {
        "marks": "TEXT",
        "doubts": "TEXT",
        "block": "INTEGER",
        "kind": "TEXT",
    },
}


class Missing(LookupError):
    pass


class Store:
    def __init__(self, path: Path, visit: bool = False):
        """visit is for a program that only adds something while another may be at work."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._update()
        if not visit:
            self._end_old_work()

    def _update(self) -> None:
        """Brings a database of an earlier version up to date."""
        self._db.executescript(_SCHEMA)
        old = {row["name"] for row in self._db.execute("PRAGMA table_info(documents)")}
        if "handwritten" in old:
            # Until version 0.7, this choice was only offered for handwriting.
            self._db.execute(
                "ALTER TABLE documents RENAME COLUMN handwritten TO accurate"
            )
        for table, columns in _ADDED.items():
            known = {row["name"] for row in self._db.execute(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in known:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

    def _end_old_work(self) -> None:
        """Work that was interrupted by a crash starts again."""
        self._db.execute("UPDATE pages SET status = 'queued' WHERE status = 'running'")
        self._db.execute(
            "UPDATE messages SET state = 'failed', text = 'This was interrupted.'"
            " WHERE state = 'thinking'"
        )

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def copy_to(self, path: Path) -> None:
        with self._lock:
            target = sqlite3.connect(path)
            try:
                self._db.backup(target)
            finally:
                target.close()

    def take_from(self, source: sqlite3.Connection) -> None:
        """Replaces everything by the content of another database."""
        with self._lock:
            source.backup(self._db)
            self._update()
            self._end_old_work()

    @contextmanager
    def _write(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def _all(self, sql: str, *values) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, values)]

    def _one(self, sql: str, *values) -> dict:
        rows = self._all(sql, *values)
        if not rows:
            raise Missing("not found")
        return rows[0]

    # Documents and pages

    def add_document(
        self,
        name: str,
        file: str,
        language: str,
        accurate: bool,
        pages: list[float],
        prepare: bool = False,
        reader: str = "local",
        status: str = "queued",
    ) -> str:
        """pages holds each page's width divided by its height."""
        key = uuid.uuid4().hex
        with self._write() as db:
            db.execute(
                "INSERT INTO documents (id, name, file, language, accurate, created,"
                " prepare, reader) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (key, name, file, language, accurate, time.time(), prepare, reader),
            )
            db.executemany(
                "INSERT INTO pages (document_id, number, aspect, status)"
                " VALUES (?, ?, ?, ?)",
                [(key, number, aspect, status) for number, aspect in enumerate(pages, 1)],
            )
        return key

    def take_document(self, source: "Store", document: str, name: str, file: str) -> str:
        """Copies a document that another library has read. Returns its key here."""
        info = source.document(document)
        key = uuid.uuid4().hex

        def insert(db, table: str, row: dict) -> int:
            names = ", ".join(f'"{column}"' for column in row)
            spots = ", ".join("?" * len(row))
            return db.execute(
                f"INSERT INTO {table} ({names}) VALUES ({spots})", tuple(row.values())
            ).lastrowid

        with self._write() as db:
            head = {x: info[x] for x in ("language", "accurate", "prepare", "reader")}
            insert(
                db,
                "documents",
                head | {"id": key, "name": name, "file": file, "created": time.time()},
            )
            for page in source._all("SELECT * FROM pages WHERE document_id = ?", document):
                old = page.pop("id")
                # Nothing starts to be read in the other library by itself.
                if page["status"] not in ("done", "failed"):
                    page["status"] = "cancelled"
                page_id = insert(db, "pages", page | {"document_id": key})
                lines = {}
                for line in source._all("SELECT * FROM lines WHERE page_id = ?", old):
                    line_id = line.pop("id")
                    lines[line_id] = insert(db, "lines", line | {"page_id": page_id})
                for item in source._all("SELECT * FROM highlights WHERE page_id = ?", old):
                    del item["id"]
                    place = {"page_id": page_id, "line_id": lines.get(item["line_id"])}
                    insert(db, "highlights", item | place)
        return key

    def documents(self) -> list[dict]:
        rows = self._all("SELECT * FROM documents ORDER BY created DESC")
        return [self._with_pages(row) for row in rows]

    def document(self, key: str) -> dict:
        return self._with_pages(self._one("SELECT * FROM documents WHERE id = ?", key))

    def _with_pages(self, document: dict) -> dict:
        document["accurate"] = bool(document["accurate"])
        document["prepare"] = bool(document["prepare"])
        document["pages"] = self._all(
            "SELECT number, aspect, angle, status, error, engine, seconds FROM pages"
            " WHERE document_id = ? ORDER BY number",
            document["id"],
        )
        return document

    def delete_document(self, key: str) -> None:
        self.document(key)
        with self._write() as db:
            db.execute("DELETE FROM documents WHERE id = ?", (key,))

    def set_file(self, key: str, file: str) -> None:
        with self._write() as db:
            db.execute("UPDATE documents SET file = ? WHERE id = ?", (file, key))

    def set_prepare(self, key: str, prepare: bool) -> None:
        self.document(key)
        with self._write() as db:
            db.execute("UPDATE documents SET prepare = ? WHERE id = ?", (prepare, key))

    def page(self, document: str, number: int) -> dict:
        return self._one(
            "SELECT * FROM pages WHERE document_id = ? AND number = ?", document, number
        )

    def set_shape(self, page_id: int, angle: float, aspect: float) -> None:
        """Notes how far the page is turned to stand upright, and its shape then."""
        with self._write() as db:
            db.execute(
                "UPDATE pages SET angle = ?, aspect = ? WHERE id = ?",
                (angle, aspect, page_id),
            )

    def set_kind(self, page_id: int, block: int, kind: str) -> None:
        """Changes what a block of the page is, such as a heading or a table."""
        with self._write() as db:
            changed = db.execute(
                "UPDATE lines SET kind = ? WHERE page_id = ? AND block = ?",
                (kind, page_id, block),
            ).rowcount
        if not changed:
            raise Missing("this page has no such section")

    def set_doubts(self, line_id: int, doubts: list[float]) -> None:
        with self._write() as db:
            db.execute(
                "UPDATE lines SET doubts = ? WHERE id = ?", (json.dumps(doubts), line_id)
            )

    def has_edits(self, page_id: int) -> bool:
        return bool(
            self._all("SELECT 1 FROM lines WHERE page_id = ? AND edited LIMIT 1", page_id)
        )

    def occurs(self, document: str, word: str) -> bool:
        """Whether the word stands in one piece anywhere in the document."""
        pattern = re.compile(rf"(?<![\w-]){re.escape(word)}(?![\w-])", re.IGNORECASE)
        rows = self._all(
            "SELECT l.text FROM lines l JOIN pages p ON p.id = l.page_id"
            " WHERE p.document_id = ? AND l.text LIKE ? LIMIT 50",
            document,
            f"%{word}%",
        )
        return any(pattern.search(row["text"]) for row in rows)

    # What the app remembers between two starts

    def remembered(self, name: str) -> str | None:
        rows = self._all("SELECT value FROM state WHERE name = ?", name)
        return rows[0]["value"] if rows else None

    def remember(self, name: str, value: str) -> None:
        with self._write() as db:
            db.execute("INSERT OR REPLACE INTO state VALUES (?, ?)", (name, value))

    # Queue

    def next_page(self, viewed: tuple[str, int] | None) -> dict | None:
        """The page being viewed goes first, then the pages after it."""
        document, number = viewed or ("", 0)
        rows = self._all(
            "SELECT p.*, d.file, d.language, d.accurate,"
            " coalesce(p.reader, d.reader) AS helper FROM pages p"
            " JOIN documents d ON d.id = p.document_id WHERE p.status = 'queued'"
            " ORDER BY p.document_id != ?1, p.document_id = ?1 AND p.number < ?2,"
            " d.created, p.number LIMIT 1",
            document,
            number,
        )
        return rows[0] if rows else None

    def set_status(
        self,
        page_id: int,
        status: str,
        error: str | None = None,
        engine: str | None = None,
        seconds: float | None = None,
    ) -> None:
        with self._write() as db:
            db.execute(
                "UPDATE pages SET status = ?, error = ?, seconds = ?,"
                " engine = coalesce(?, engine) WHERE id = ?",
                (status, error, seconds, engine, page_id),
            )

    def queue(
        self, document: str, number: int | None = None, reader: str | None = None
    ) -> None:
        """reader is who reads these pages. None keeps the document's choice."""
        self.document(document)
        with self._write() as db:
            db.execute(
                "UPDATE pages SET status = 'queued', error = NULL, reader = ?"
                " WHERE document_id = ? AND (? IS NULL OR number = ?)"
                " AND status != 'running'",
                (reader, document, number, number),
            )

    def choose_pages(self, document: str, numbers: set[int]) -> None:
        """Queues those of these pages that have not been read, and no others."""
        with self._write() as db:
            for page in db.execute(
                "SELECT id, number, status FROM pages WHERE document_id = ?", (document,)
            ).fetchall():
                if page["status"] != "done":
                    status = "queued" if page["number"] in numbers else "cancelled"
                    db.execute(
                        "UPDATE pages SET status = ?, error = NULL WHERE id = ?",
                        (status, page["id"]),
                    )

    def cancel(self, document: str) -> None:
        with self._write() as db:
            db.execute(
                "UPDATE pages SET status = 'cancelled'"
                " WHERE document_id = ? AND status = 'queued'",
                (document,),
            )

    # Lines

    def lines(self, page_id: int) -> list[dict]:
        rows = self._all(
            "SELECT * FROM lines WHERE page_id = ? ORDER BY place, id", page_id
        )
        return mark([self._line(row) for row in rows])

    @staticmethod
    def _line(row: dict) -> dict:
        return row | {
            "polygon": json.loads(row["polygon"]),
            "marks": json.loads(row["marks"] or "null"),
            "doubts": json.loads(row["doubts"] or "null"),
            "edited": bool(row["edited"]),
        }

    def line(self, line_id: int) -> dict:
        row = self._one(
            "SELECT l.*, p.document_id, p.number AS page FROM lines l"
            " JOIN pages p ON p.id = l.page_id WHERE l.id = ?",
            line_id,
        )
        return self._line(row)

    def document_lines(self, document: str) -> list[dict]:
        rows = self._all(
            "SELECT l.*, p.number AS page FROM lines l JOIN pages p ON p.id = l.page_id"
            " WHERE p.document_id = ? ORDER BY p.number, l.place, l.id",
            document,
        )
        lines = [self._line(row) for row in rows]
        pages = itertools.groupby(lines, key=lambda line: line["page"])
        return [line for _, page in pages for line in mark(list(page))]

    def text_lines(self, document: str) -> list[dict]:
        """The lines that are text, without printed page numbers."""
        return [x for x in self.document_lines(document) if x["role"] == "text"]

    def replace_lines(self, page_id: int, lines: list[dict]) -> None:
        """Stores a new OCR result. Lines the user has edited stay as they are."""
        with self._write() as db:
            kept = [
                self._line(dict(row))
                for row in db.execute(
                    "SELECT * FROM lines WHERE page_id = ? AND edited = 1", (page_id,)
                )
            ]
            # The user's highlights stay and look for their words in the new text. Those
            # from the scan are found again, except on lines that are not replaced.
            waiting = db.execute(
                "SELECT h.*, l.text FROM highlights h LEFT JOIN lines l ON l.id = h.line_id"
                " WHERE h.page_id = ? AND h.source = 'user' AND coalesce(l.edited, 0) = 0",
                (page_id,),
            ).fetchall()
            db.execute(
                "DELETE FROM highlights WHERE page_id = ?1 AND source = 'scan' AND line_id"
                " IN (SELECT id FROM lines WHERE page_id = ?1 AND edited = 0)",
                (page_id,),
            )
            db.execute("DELETE FROM lines WHERE page_id = ? AND edited = 0", (page_id,))
            for place, line in enumerate(lines):
                same = [k for k in kept if _overlap(k["polygon"], line["polygon"]) > 0.5]
                if same:
                    db.execute(
                        "UPDATE lines SET place = ?, block = ?, kind = ? WHERE id = ?",
                        (place, line.get("block"), line.get("kind"), same[0]["id"]),
                    )
                    continue
                key = db.execute(
                    "INSERT INTO lines (page_id, place, polygon, direction, original,"
                    " text, confidence, marks, doubts, block, kind)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        page_id,
                        place,
                        json.dumps(line["polygon"]),
                        line["direction"],
                        line["text"],
                        line["text"],
                        line["confidence"],
                        json.dumps(line.get("marks")),
                        json.dumps(line.get("doubts")),
                        line.get("block"),
                        line.get("kind"),
                    ),
                ).lastrowid
                for start, end, color in line.get("highlights") or ():
                    self._highlight(
                        db,
                        (page_id, key, start, end, color, "", "scan"),
                        line["text"][start:end],
                        line["polygon"],
                    )
            self._place_again(db, page_id, waiting)
            # Marks of the scan that the user has already made their own.
            db.execute(
                "DELETE FROM highlights WHERE page_id = ? AND source = 'scan' AND EXISTS"
                " (SELECT 1 FROM highlights u WHERE u.line_id = highlights.line_id"
                "  AND u.source = 'user' AND min(u.\"end\", highlights.\"end\")"
                "  - max(u.start, highlights.start)"
                "  > 0.6 * (highlights.\"end\" - highlights.start))",
                (page_id,),
            )

    @staticmethod
    def _highlight(db, values: tuple, quote: str, polygon: list) -> int:
        """values: page, line, start, end, colour, note and source."""
        return db.execute(
            'INSERT INTO highlights (page_id, line_id, start, "end", color, note, source,'
            " quote, polygon, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*values, quote, json.dumps(polygon), time.time()),
        ).lastrowid

    @staticmethod
    def _place_again(db, page_id: int, waiting: list) -> None:
        """Finds the lines that highlights belong to after a page was read again."""
        lines = [
            (row["id"], row["text"], json.loads(row["polygon"]))
            for row in db.execute(
                "SELECT id, text, polygon FROM lines WHERE page_id = ?", (page_id,)
            )
        ]
        for item in waiting:
            old = json.loads(item["polygon"])
            fitting = [x for x in lines if _overlap(old, x[2]) > 0.3]
            # The text may have moved to a neighbouring line, so the words count first.
            best = max(
                fitting,
                key=lambda x: (item["quote"] in x[1], _overlap(old, x[2])),
                default=None,
            )
            if best is None:
                # Kept without a line. The next reading may find one.
                continue
            line_id, text, polygon = best
            place = text.find(item["quote"])
            if place >= 0:
                start, end = place, place + len(item["quote"])
            else:
                start, end = moved(
                    item["text"] or "", text, item["start"], item["end"], item["quote"]
                )
            if start >= end:
                # Better the whole line than a note that nobody finds again.
                start, end = 0, len(text)
            db.execute(
                'UPDATE highlights SET line_id = ?, start = ?, "end" = ?, polygon = ?'
                " WHERE id = ?",
                (line_id, start, end, json.dumps(polygon), item["id"]),
            )

    # Highlights

    def highlights(self, document: str) -> list[dict]:
        """All highlights of the document that have a place, in reading order."""
        return self._all(
            'SELECT h.id, h.line_id AS line, h.start, h."end", h.color, h.note, h.source,'
            " p.number AS page, l.text FROM highlights h JOIN pages p ON p.id = h.page_id"
            " JOIN lines l ON l.id = h.line_id"
            ' WHERE p.document_id = ? AND h.start < h."end"'
            " ORDER BY p.number, l.place, h.start, h.id",
            document,
        )

    def page_highlights(self, page_id: int) -> list[dict]:
        return self._all(
            'SELECT id, line_id, start, "end", color, note, source FROM highlights'
            ' WHERE page_id = ? AND line_id IS NOT NULL AND start < "end" ORDER BY id',
            page_id,
        )

    def highlight(self, key: int) -> dict:
        return self._one(
            "SELECT h.*, p.document_id, p.number AS page FROM highlights h"
            " JOIN pages p ON p.id = h.page_id WHERE h.id = ?",
            key,
        )

    def add_highlight(
        self, document: str, anchor: dict, color: str, note: str = ""
    ) -> int:
        line = self.line(anchor["line"])
        if line["document_id"] != document:
            raise Missing("not found")
        start, end = anchor["start"], anchor["end"]
        if not 0 <= start < end or line["text"][start:end] != anchor["found"]:
            raise Conflict("the text has changed in the meantime")
        with self._write() as db:
            # A new colour on the same words replaces the old one, but never a note.
            db.execute(
                "DELETE FROM highlights WHERE line_id = ? AND start >= ?"
                ' AND "end" <= ? AND note = \'\'',
                (line["id"], start, end),
            )
            return self._highlight(
                db,
                (line["page_id"], line["id"], start, end, color, note, "user"),
                anchor["found"],
                line["polygon"],
            )

    def change_highlight(self, key: int, color: str | None, note: str | None) -> None:
        self.highlight(key)
        with self._write() as db:
            # What the user has worked on is theirs, even if it came from the scan.
            db.execute(
                "UPDATE highlights SET color = coalesce(?, color),"
                " note = coalesce(?, note), source = 'user' WHERE id = ?",
                (color, note, key),
            )

    def delete_highlight(self, key: int) -> None:
        self.highlight(key)
        with self._write() as db:
            db.execute("DELETE FROM highlights WHERE id = ?", (key,))

    def settle_page_numbers(self, document: str) -> int:
        """Separates printed page numbers that were read as part of the text.

        The other pages of the document tell which number to expect and where it
        stands. Returns how many pages were changed.
        """
        pages: dict[int, list[dict]] = {}
        for line in self.document_lines(document):
            pages.setdefault(line["page"], []).append(line)
        numbers, places = {}, []
        for page, lines in pages.items():
            for line in lines:
                if line["role"] == "page_number":
                    numbers[page] = printed_number(line["original"])
                    places.append(line["polygon"])
        ahead = offset(numbers)
        if ahead is None:
            return 0
        usual = sorted(places, key=lambda p: p[0][1])[len(places) // 2]
        changed = 0
        for page, lines in pages.items():
            if not stuck_number(lines, page + ahead):
                continue
            first, second = lines[:2]
            number, rest = first["text"].split(maxsplit=1)
            xs = [x for x, _ in first["polygon"]]
            narrow = max(xs) - min(xs) < 0.15
            # Just above the text, if the usual place would overlap it.
            top = min(y for _, y in first["polygon"])
            lift = max(0.0, max(y for _, y in usual) - top)
            box = [[x, max(0.0, y - lift)] for x, y in usual]
            with self._write() as db:
                if narrow:
                    # The box is that of the number. The words belong to the next line.
                    db.execute(
                        "UPDATE lines SET original = ?1, text = ?1, marks = NULL,"
                        " doubts = NULL"
                        " WHERE id = ?2",
                        (number, first["id"]),
                    )
                    text = f"{rest} {second['text']}"
                    db.execute(
                        "UPDATE lines SET original = ?1, text = ?1, marks = NULL,"
                        " doubts = NULL"
                        " WHERE id = ?2",
                        (text, second["id"]),
                    )
                else:
                    marks = first["marks"][1:] if first["marks"] else None
                    doubts = first["doubts"][1:] if first["doubts"] else None
                    db.execute(
                        "UPDATE lines SET original = ?1, text = ?1, marks = ?2,"
                        " doubts = ?3 WHERE id = ?4",
                        (rest, json.dumps(marks), json.dumps(doubts), first["id"]),
                    )
                    db.execute(
                        "INSERT INTO lines (page_id, place, polygon, direction,"
                        " original, text, confidence) VALUES (?, ?, ?, ?, ?, ?, 0)",
                        (
                            first["page_id"],
                            first["place"] - 0.5,
                            json.dumps(box),
                            first["direction"],
                            number,
                            number,
                        ),
                    )
            changed += 1
        return changed

    # Changes

    def change(
        self,
        document: str,
        texts: dict[int, tuple[str, str]],
        source: str,
        label: str,
        later: tuple[str, str] | None = None,
    ) -> int | None:
        """Changes several lines as one step. texts: line id -> (expected, new).

        later is (find, replacement) for pages that have not been read yet.
        """
        with self._write() as db:
            work = []
            for line_id, (expected, new) in texts.items():
                row = db.execute(
                    "SELECT l.text FROM lines l JOIN pages p ON p.id = l.page_id"
                    " WHERE l.id = ? AND p.document_id = ?",
                    (line_id, document),
                ).fetchone()
                if row is None:
                    raise Missing(f"line {line_id} not found")
                if row["text"] != expected:
                    raise Conflict("the text has changed in the meantime")
                if new != expected:
                    work.append((line_id, expected, new))
            if not work and not later:
                return None
            # A new change ends the chance to redo what was undone before.
            db.execute(
                "DELETE FROM changes WHERE document_id = ? AND undone = 1", (document,)
            )
            key = db.execute(
                "INSERT INTO changes (document_id, source, label, created)"
                " VALUES (?, ?, ?, ?)",
                (document, source, label, time.time()),
            ).lastrowid
            db.executemany(
                "INSERT INTO versions (change_id, line_id, before, after)"
                f" VALUES ({key}, ?, ?, ?)",
                work,
            )
            for line_id, _, new in work:
                self._set_text(db, line_id, new)
            if later:
                db.execute(
                    "INSERT INTO rules (document_id, change_id, find, replacement)"
                    " VALUES (?, ?, ?, ?)",
                    (document, key, *later),
                )
        return key

    def rules(self, document: str) -> list[dict]:
        """Changes that also apply to pages read later. Undoing one ends it."""
        return self._all(
            "SELECT r.* FROM rules r JOIN changes c ON c.id = r.change_id"
            " WHERE r.document_id = ? AND c.undone = 0 ORDER BY r.id",
            document,
        )

    def extend_change(self, change: int, texts: dict[int, tuple[str, str]]) -> None:
        """Adds lines to an earlier change, so that one undo still reverts it all."""
        with self._write() as db:
            for line_id, (before, after) in texts.items():
                db.execute(
                    "INSERT INTO versions (change_id, line_id, before, after)"
                    " VALUES (?, ?, ?, ?)",
                    (change, line_id, before, after),
                )
                self._set_text(db, line_id, after)

    @staticmethod
    def _set_text(db, line_id: int, text: str) -> None:
        marked = db.execute(
            'SELECT h.id, h.start, h."end", h.quote, l.text FROM highlights h'
            " JOIN lines l ON l.id = h.line_id WHERE l.id = ?",
            (line_id,),
        ).fetchall()
        for row in marked:
            start, end = moved(row["text"], text, row["start"], row["end"], row["quote"])
            db.execute(
                'UPDATE highlights SET start = ?, "end" = ? WHERE id = ?',
                (start, end, row["id"]),
            )
        db.execute(
            "UPDATE lines SET text = ?, edited = (original != ?) WHERE id = ?",
            (text, text, line_id),
        )

    def step(self, document: str, back: bool) -> dict | None:
        """Undoes the last change, or redoes the last undone one."""
        self.document(document)
        order = "DESC" if back else "ASC"
        with self._write() as db:
            row = db.execute(
                "SELECT * FROM changes WHERE document_id = ? AND undone = ?"
                f" ORDER BY id {order} LIMIT 1",
                (document, 0 if back else 1),
            ).fetchone()
            if row is None:
                return None
            for version in db.execute(
                f"SELECT * FROM versions WHERE change_id = ? ORDER BY id {order}",
                (row["id"],),
            ).fetchall():
                text = version["before"] if back else version["after"]
                self._set_text(db, version["line_id"], text)
            db.execute(
                "UPDATE changes SET undone = ? WHERE id = ?", (int(back), row["id"])
            )
            first = db.execute(
                "SELECT l.id AS line, p.number AS page FROM versions v"
                " JOIN lines l ON l.id = v.line_id JOIN pages p ON p.id = l.page_id"
                " WHERE v.change_id = ? ORDER BY p.number, l.place LIMIT 1",
                (row["id"],),
            ).fetchone()
            return dict(row) | (dict(first) if first else {"line": None, "page": None})

    # Chat

    def add_message(
        self, document: str, role: str, text: str, state: str, anchor: dict | None
    ) -> int:
        self.document(document)
        place = anchor or {}
        with self._write() as db:
            return db.execute(
                'INSERT INTO messages (document_id, role, text, state, line_id, start,'
                ' "end", quote, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (
                    document,
                    role,
                    text,
                    state,
                    place.get("line"),
                    place.get("start"),
                    place.get("end"),
                    place.get("found"),
                    time.time(),
                ),
            ).lastrowid

    def update_message(
        self, key: int, text: str, state: str, proposal: dict | None
    ) -> None:
        saved = json.dumps(proposal, ensure_ascii=False) if proposal else None
        with self._write() as db:
            db.execute(
                "UPDATE messages SET text = ?, state = ?, proposal = ? WHERE id = ?",
                (text, state, saved, key),
            )

    @staticmethod
    def _message(row: dict) -> dict:
        return row | {"proposal": json.loads(row["proposal"] or "null")}

    def message(self, key: int) -> dict:
        return self._message(self._one("SELECT * FROM messages WHERE id = ?", key))

    def messages(self, document: str) -> list[dict]:
        rows = self._all(
            "SELECT * FROM messages WHERE document_id = ? ORDER BY id", document
        )
        return [self._message(row) for row in rows]

    def clear_messages(self, document: str) -> None:
        with self._write() as db:
            db.execute(
                "DELETE FROM messages WHERE document_id = ? AND state != 'thinking'",
                (document,),
            )

    def history(self, line_id: int) -> list[dict]:
        return self._all(
            "SELECT v.before, v.after, c.source, c.label, c.created, c.undone"
            " FROM versions v JOIN changes c ON c.id = v.change_id"
            " WHERE v.line_id = ? ORDER BY v.id",
            line_id,
        )


def _overlap(a: list, b: list) -> float:
    """Shared area as a share of the smaller box."""

    def box(polygon):
        xs, ys = zip(*polygon, strict=True)
        return min(xs), min(ys), max(xs), max(ys)

    (al, at, ar, ab), (bl, bt, br, bb) = box(a), box(b)
    shared = max(0, min(ar, br) - max(al, bl)) * max(0, min(ab, bb) - max(at, bt))
    smaller = min((ar - al) * (ab - at), (br - bl) * (bb - bt))
    return shared / smaller if smaller > 0 else 0.0
