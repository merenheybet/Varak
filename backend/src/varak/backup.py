"""Keeps copies of the texts, corrections and notes of the last days.

The scans themselves are not copied: they are large, and the user still has the originals.
"""

import re
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

KEEP = 7
_NAME = re.compile(r"(?:varak|ocrllm)-(\d{4}-\d{2}-\d{2}(?:-before-restore)?)\.db")


class Backups:
    def __init__(self, folder: Path, store):
        self._folder = folder
        self._store = store
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        # Not right at the start, when there is enough to do.
        while not self._stop.wait(20):
            try:
                self.make()
            except (OSError, sqlite3.Error):
                pass  # Tried again the next time.
            if self._stop.wait(3600):
                return

    def make(self, today: date | None = None, extra: str = "") -> Path | None:
        """Makes the copy of today, unless there is one or nothing to copy."""
        target = self._folder / f"varak-{(today or date.today()).isoformat()}{extra}.db"
        if (target.exists() and not extra) or not self._store.documents():
            return None
        self._folder.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".partial")
        partial.unlink(missing_ok=True)
        self._store.copy_to(partial)
        partial.replace(target)
        for old in self._files()[KEEP:]:
            old.unlink(missing_ok=True)
        return target

    def _files(self) -> list[Path]:
        """The newest first."""
        found = [x for x in self._folder.glob("*.db") if _NAME.fullmatch(x.name)]
        return sorted(found, key=lambda x: x.stat().st_mtime, reverse=True)

    def list(self) -> list[dict]:
        return [
            {"name": x.name, "created": x.stat().st_mtime, "documents": self._count(x)}
            for x in self._files()
        ]

    @staticmethod
    def _count(path: Path) -> int:
        db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            return db.execute("SELECT count(*) FROM documents").fetchone()[0]
        except sqlite3.Error:
            return 0
        finally:
            db.close()

    def restore(self, name: str) -> None:
        """Goes back to a copy. What is there now is copied first."""
        path = self._folder / name
        if not _NAME.fullmatch(name) or not path.is_file():
            raise FileNotFoundError(name)
        # Read before the present state is copied, which could push this one out.
        kept = sqlite3.connect(":memory:")
        source = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            source.backup(kept)
            self.make(datetime.now().date(), "-before-restore")
            self._store.take_from(kept)
        finally:
            source.close()
            kept.close()
