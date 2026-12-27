"""All documents and their history, in one SQLite file."""

import itertools
import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ocrllm.roles import mark

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, file TEXT NOT NULL,
  language TEXT NOT NULL, handwritten INTEGER NOT NULL, created REAL NOT NULL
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
    "pages": {"reader": "TEXT"},
    "lines": {"marks": "TEXT"},
}


class Missing(LookupError):
    pass


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)
        for table, columns in _ADDED.items():
            known = {row["name"] for row in self._db.execute(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in known:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        # Work that was interrupted by a crash starts again.
        self._db.execute("UPDATE pages SET status = 'queued' WHERE status = 'running'")
        self._db.execute(
            "UPDATE messages SET state = 'failed', text = 'This was interrupted.'"
            " WHERE state = 'thinking'"
        )

    def close(self) -> None:
        with self._lock:
            self._db.close()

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
        handwritten: bool,
        pages: list[float],
        prepare: bool = False,
        reader: str = "local",
    ) -> str:
        """pages holds each page's width divided by its height."""
        key = uuid.uuid4().hex
        with self._write() as db:
            db.execute(
                "INSERT INTO documents (id, name, file, language, handwritten, created,"
                " prepare, reader) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (key, name, file, language, handwritten, time.time(), prepare, reader),
            )
            db.executemany(
                "INSERT INTO pages (document_id, number, aspect) VALUES (?, ?, ?)",
                [(key, number, aspect) for number, aspect in enumerate(pages, 1)],
            )
        return key

    def documents(self) -> list[dict]:
        rows = self._all("SELECT * FROM documents ORDER BY created DESC")
        return [self._with_pages(row) for row in rows]

    def document(self, key: str) -> dict:
        return self._with_pages(self._one("SELECT * FROM documents WHERE id = ?", key))

    def _with_pages(self, document: dict) -> dict:
        document["handwritten"] = bool(document["handwritten"])
        document["prepare"] = bool(document["prepare"])
        document["pages"] = self._all(
            "SELECT number, aspect, status, error, engine, seconds FROM pages"
            " WHERE document_id = ? ORDER BY number",
            document["id"],
        )
        return document

    def delete_document(self, key: str) -> None:
        self.document(key)
        with self._write() as db:
            db.execute("DELETE FROM documents WHERE id = ?", (key,))

    def set_prepare(self, key: str, prepare: bool) -> None:
        self.document(key)
        with self._write() as db:
            db.execute("UPDATE documents SET prepare = ? WHERE id = ?", (prepare, key))

    def page(self, document: str, number: int) -> dict:
        return self._one(
            "SELECT * FROM pages WHERE document_id = ? AND number = ?", document, number
        )

    # Queue

    def next_page(self, viewed: tuple[str, int] | None) -> dict | None:
        """The page being viewed goes first, then the pages after it."""
        document, number = viewed or ("", 0)
        rows = self._all(
            "SELECT p.*, d.file, d.language, d.handwritten,"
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
            db.execute("DELETE FROM lines WHERE page_id = ? AND edited = 0", (page_id,))
            for place, line in enumerate(lines):
                same = [k for k in kept if _overlap(k["polygon"], line["polygon"]) > 0.5]
                if same:
                    db.execute(
                        "UPDATE lines SET place = ? WHERE id = ?", (place, same[0]["id"])
                    )
                    continue
                db.execute(
                    "INSERT INTO lines (page_id, place, polygon, direction, original,"
                    " text, confidence, marks) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        page_id,
                        place,
                        json.dumps(line["polygon"]),
                        line["direction"],
                        line["text"],
                        line["text"],
                        line["confidence"],
                        json.dumps(line.get("marks")),
                    ),
                )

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
            return dict(row)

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
