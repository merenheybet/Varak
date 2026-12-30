"""ocrllm on the command line: reads files and whole folders into text files.

It uses the same reading as the app, with a library of its own, so the documents in the
app stay as they are. What was read is kept there for a month. An interrupted run goes
on where it stopped, and another format does not need another reading.
"""

import argparse
import getpass
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_data_dir

from ocrllm.languages import LANGUAGES

FORMATS = {"docx": "docx", "word": "docx", "pdf": "pdf", "txt": "txt", "md": "md"}
FILE_TYPES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
AMOUNTS = {"few": 1, "more": 2, "many": 3}
KEEP_DAYS = 30
# Files whose pages are waiting while others are read, so that nothing has to pause.
AHEAD = 4
# Seconds per page, measured on a MacBook with M4, until this computer has its own.
USUAL = {
    "ppocr5": 3,
    "ppocr6": 9,
    "nuqta-placed": 16,
    "mixed": 9,
    "accurate": 50,
    "server": 11,
}

EXAMPLES = """examples:
  ocrllm scan.pdf                           writes scan.docx next to it
  ocrllm books -r -f pdf -o results         a whole folder, as searchable PDFs
  ocrllm letter.jpg --accurate -f txt -f md handwriting, in two formats
  ocrllm scan.pdf --mark                    marks words that may be wrong
  ocrllm page.png -o -                      prints the text
"""


class Problem(Exception):
    """Something the user can do something about, in plain words."""


@dataclass
class Target:
    format: str
    path: Path
    # Why nothing is written, if so.
    skip: str | None = None


@dataclass
class Job:
    source: Path
    shown: str
    targets: list[Target]
    key: str = ""
    file: Path | None = None
    aspects: list[float] = field(default_factory=list)
    numbers: set[int] = field(default_factory=set)
    document: str = ""
    # Pages that are read in this run, not in an earlier one.
    fresh: set[int] = field(default_factory=set)
    # A copy without its password, that exists only while the file is being read.
    unlocked: Path | None = None

    @property
    def wanted(self) -> list[Target]:
        return [target for target in self.targets if not target.skip]


# What was asked for


def _pages(text: str) -> list[tuple[int, int | None]]:
    """ "3", "10-50", "10-" and lists of these."""
    result = []
    for part in text.split(","):
        first, dash, last = part.strip().partition("-")
        try:
            start = int(first)
            end = (int(last) if last else None) if dash else start
        except ValueError:
            raise argparse.ArgumentTypeError(f"'{text}' is not like 3 or 10-50") from None
        if start < 1 or (end is not None and end < start):
            raise argparse.ArgumentTypeError(f"'{text}' has no pages in it")
        result.append((start, end))
    return result


def _format(text: str) -> str:
    try:
        return FORMATS[text.lower().lstrip(".")]
    except KeyError:
        raise argparse.ArgumentTypeError(
            f"'{text}' is not one of docx, pdf, txt and md"
        ) from None


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="ocrllm",
        description="Reads scans, photos and PDFs, and writes their text into files.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add = result.add_argument
    add("paths", nargs="+", type=Path, metavar="FILE", help="files or folders")
    add("-r", "--recursive", action="store_true", help="also read folders in folders")
    add(
        "-f",
        "--format",
        action="append",
        type=_format,
        metavar="FORMAT",
        help="docx (usual), pdf with searchable text, txt or md. Can be given several"
        " times",
    )
    add(
        "-o",
        "--output",
        metavar="FOLDER",
        help="where to write, instead of next to each file. - prints the text",
    )
    add(
        "--mark",
        choices=AMOUNTS,
        help="mark words that may be wrong: few (usual), more or many. Yellow in Word"
        " and PDF, (?) in text",
    )
    add("--report", action="store_true", help="list the words that may be wrong")
    how = result.add_argument_group("reading")
    add = how.add_argument
    add(
        "--accurate",
        action="store_true",
        help="for handwriting and old print. Much slower",
    )
    add(
        "--lang",
        choices=LANGUAGES,
        default="auto",
        help="the language, if all files have the same. Usually found out by itself",
    )
    add("--pages", type=_pages, metavar="10-50", help="only these pages")
    add(
        "--server",
        action="store_true",
        help="read on the other computer that is set up in the app",
    )
    add("--gentle", action="store_true", help="rest after each page, to stay cooler")
    add("--password", action="store_true", help="ask for the password of locked PDFs")
    what = result.add_argument_group("writing")
    add = what.add_argument
    add("--join-pages", action="store_true", help="do not keep the pages apart")
    add("--keep-lines", action="store_true", help="keep every line as on the scan")
    add("--headers", action="store_true", help="include headers and footers")
    add("--add", action="store_true", help="also put the files into the app")
    add(
        "--force",
        action="store_true",
        help="read again, and replace files that exist already",
    )
    add(
        "--dry-run",
        action="store_true",
        help="only show what would be read, and how long it may take",
    )
    return result


def _arguments(given: list[str]) -> argparse.Namespace:
    # "--mark scan.pdf" would otherwise take the file for the amount.
    words = []
    for index, word in enumerate(given):
        after = given[index + 1] if index + 1 < len(given) else ""
        words.append("--mark=few" if word == "--mark" and after not in AMOUNTS else word)
    own = parser()
    args = own.parse_args(words)
    args.prints = args.output == "-"
    if not args.format:
        args.format = ["txt" if args.prints else "docx"]
    args.format = list(dict.fromkeys(args.format))
    if args.prints:
        if len(args.format) > 1 or args.format[0] not in ("txt", "md"):
            own.error("only one of txt and md can be printed")
        if args.report:
            own.error("--report cannot be combined with -o -")
    elif args.output is not None:
        folder = Path(args.output)
        if folder.is_file() or (
            folder.suffix.lower().lstrip(".") in FORMATS and not folder.is_dir()
        ):
            own.error("-o takes a folder. The files in it are named after the scans")
    return args


# Which files


def _is_scan(path: Path) -> bool:
    name = path.name.lower()
    known = path.suffix.lower() in FILE_TYPES and not name.endswith(".ocr.pdf")
    return known and not name.startswith(".")


def _found_in(folder: Path, recursive: bool, avoid: Path | None) -> list[Path]:
    result = []
    for place, folders, names in os.walk(folder):
        here = Path(place)
        folders[:] = sorted(
            name
            for name in folders
            if recursive
            and not name.startswith(".")
            and (avoid is None or (here / name).resolve() != avoid)
        )
        result += [here / name for name in sorted(names) if _is_scan(here / name)]
    return result


def _target(source: Path, folder: Path, format: str) -> Path:
    # scan.pdf and scan.jpg would both become scan.docx.
    twins = [
        x
        for x in source.parent.iterdir()
        if x.stem.lower() == source.stem.lower() and _is_scan(x) and x.name != source.name
    ]
    name = source.name if twins else source.stem
    if format == "pdf" and folder.resolve() == source.parent.resolve():
        # The scan itself is never replaced.
        return folder / f"{name}.ocr.pdf"
    return folder / f"{name}.{format}"


def collect(args) -> tuple[list[Job], list[tuple[str, str]]]:
    """The files to read, and those that cannot be, with the reason."""
    output = None if args.prints or args.output is None else Path(args.output)
    avoid = output.resolve() if output else None
    jobs, failed, seen = [], [], set()
    taken: dict[Path, str] = {}
    for given in args.paths:
        if given.is_dir():
            files = _found_in(given, args.recursive, avoid)
            if not files:
                hint = "" if args.recursive else ". Use -r to look into its folders"
                failed.append((str(given), f"no scans in this folder{hint}"))
        elif not given.exists():
            failed.append((str(given), "there is no such file"))
            continue
        elif given.suffix.lower() not in FILE_TYPES:
            failed.append((str(given), "only PDF and image files can be read"))
            continue
        else:
            files = [given]
        for file in files:
            source = file.resolve()
            if source in seen:
                continue
            seen.add(source)
            folder = file.parent
            if output:
                inside = file.parent.relative_to(given) if given.is_dir() else Path()
                folder = output / inside
            targets = []
            for format in args.format:
                path = Path("-") if args.prints else _target(file, folder, format)
                full = path.resolve()
                if not args.prints and taken.setdefault(full, str(file)) != str(file):
                    raise Problem(
                        f"{taken[full]} and {file} would both be written to {path}."
                        " Please read them one after the other, into two folders"
                    )
                targets.append(Target(format, path))
            jobs.append(Job(source, str(file), targets))
    return jobs, failed


# Reading and writing


def _length(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 1:
        return "less than a minute"
    if minutes < 90:
        return f"about {minutes} min"
    return f"about {minutes / 60:.1f} hours"


def _count(number: int, name: str) -> str:
    return f"{number:,} {name}{'' if number == 1 else 's'}"


def _stamp(path: Path) -> list:
    about = path.stat()
    return [about.st_size, about.st_mtime_ns]


class Screen:
    """Messages for the user. Results go to standard output, so they stay apart."""

    def __init__(self):
        self._live = sys.stderr.isatty()
        self._shown = False

    def say(self, text: str) -> None:
        self.clear()
        print(text, file=sys.stderr, flush=True)

    def progress(self, text: str) -> None:
        if self._live:
            width = shutil.get_terminal_size().columns - 1
            print(f"\r\033[K{text[:width]}", end="", file=sys.stderr, flush=True)
            self._shown = True

    def clear(self) -> None:
        if self._shown:
            print("\r\033[K", end="", file=sys.stderr, flush=True)
            self._shown = False


class Run:
    def __init__(self, args, data: Path, read=None, keys=None):
        """read and keys can replace OCR and the keychain, for tests."""
        from ocrllm.locks import Lock
        from ocrllm.settings import Settings
        from ocrllm.store import Store
        from ocrllm.worker import READING

        self._args = args
        self._data = data
        self._home = data / "cli"
        self._read = read
        self._screen = Screen()
        self._settings = Settings(data / "settings.json", keys)
        self._alone = Lock(self._home / "run.lock")
        self._app = Lock(data / READING)
        self._failed: list[tuple[str, str]] = []
        self._written = 0
        self._skipped = 0
        self._stopped: str | None = None
        self._password: str | None = None
        self._changed = threading.Event()
        self._waiting = False
        if args.server and not self._settings.public()["server"]["ready"]:
            raise Problem("Please set up the other computer in the app's settings first")
        if not self._alone.take():
            raise Problem("ocrllm is already reading in another window")
        self._store = Store(self._home / "work.db")

    def close(self) -> None:
        self._store.close()
        self._alone.give()

    # Preparing

    def _way(self) -> str:
        from ocrllm.worker import choose_engine

        if self._args.server:
            return "server"
        return choose_engine(self._args.lang, self._args.accurate)

    def _key(self, source: Path) -> str:
        """Changes with the file and with everything that changes how it is read."""
        args = self._args
        parts = [str(source), *_stamp(source), args.lang, args.accurate, args.server]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32]

    def _look(self, job: Job) -> str:
        """Describes how the job's files are written, to notice other wishes."""
        args = self._args
        parts = [job.key, args.pages, args.mark, args.join_pages, args.keep_lines]
        return json.dumps([*parts, args.headers])

    def _reason_to_skip(self, job: Job, target: Target) -> str | None:
        if self._args.prints or self._args.force or not target.path.exists():
            return None
        note = self._store.remembered(f"made:{target.path.resolve()}")
        made = json.loads(note) if note else {}
        if made.get("source") != str(job.source) or made.get("stamp") != _stamp(target.path):
            # Never replaces what somebody else has written or corrected.
            return "exists"
        return "done" if made["look"] == self._look(job) else None

    def _open(self, job: Job) -> None:
        """Counts the pages, and unlocks the file if needed."""
        from ocrllm.ocr.images import page_aspects, unlock

        job.file = job.source
        try:
            job.aspects = page_aspects(job.source)
        except Exception as problem:
            if "password" not in str(problem).lower():
                raise Problem("this file is damaged") from problem
            if not self._args.password:
                raise Problem("locked by a password. Use --password") from problem
            if self._password is None:
                self._screen.clear()
                self._password = getpass.getpass("Password for locked PDFs: ")
            job.unlocked = self._home / "files" / f"{job.key}.pdf"
            job.unlocked.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(job.source, job.unlocked)
            try:
                unlock(job.unlocked, self._password)
                job.aspects = page_aspects(job.unlocked)
            except Exception as wrong:
                self._lock_again(job)
                raise Problem("this is not the right password") from wrong
            job.file = job.unlocked
        count = len(job.aspects)
        job.numbers = {
            number
            for first, last in self._args.pages or [(1, None)]
            for number in range(first, min(last or count, count) + 1)
        }
        if not job.numbers:
            self._lock_again(job)
            raise Problem(f"it has only {_count(count, 'page')}")

    @staticmethod
    def _lock_again(job: Job) -> None:
        if job.unlocked:
            job.unlocked.unlink(missing_ok=True)
            job.unlocked = None

    def _known(self) -> dict[str, dict]:
        """What this library has read, by the key of the job."""
        return {x["name"]: x for x in self._store.documents()}

    def _tidy(self, jobs: list[Job]) -> None:
        """Forgets old documents. Unfinished ones of other runs have to wait."""
        shutil.rmtree(self._home / "files", ignore_errors=True)
        wanted = {job.key for job in jobs}
        for key, document in self._known().items():
            if key in wanted and self._args.force:
                self._store.delete_document(document["id"])
            elif key not in wanted and time.time() - document["created"] > KEEP_DAYS * 86400:
                self._store.delete_document(document["id"])
            else:
                self._store.choose_pages(document["id"], set())

    # Time

    def _seconds(self) -> float:
        """How long a page takes, from the pages read so far."""
        known = self._store.remembered(f"speed:{self._way()}")
        return float(known) if known else USUAL[self._way()]

    def _learn(self, seconds: float) -> None:
        # The last pages count most, but no single one much.
        now = 0.9 * self._seconds() + 0.1 * seconds
        self._store.remember(f"speed:{self._way()}", f"{now:.2f}")

    def _left(self, pages: int) -> str:
        return _length(pages * self._seconds())

    # The steps

    def all(self) -> int:
        args = self._args
        jobs, self._failed = collect(args)
        for job in jobs:
            job.key = self._key(job.source)
            for target in job.targets:
                target.skip = self._reason_to_skip(job, target)
        known = self._known()
        rest = [job for job in jobs if self._has_work(job, known)]
        self._skipped = len(jobs) - len(rest)
        blocked = [t for j in jobs for t in j.targets if t.skip == "exists"]
        if args.dry_run:
            return self._show(rest, known, len(blocked))
        self._tidy(jobs)
        try:
            self._go(rest)
        finally:
            self._screen.clear()
        return self._sum_up(len(blocked))

    def _has_work(self, job: Job, known: dict[str, dict]) -> bool:
        if job.wanted:
            return True
        document = known.get(job.key)
        if not document:
            # Nothing is read again only to list its doubtful words or to add it.
            return False
        # Pages that failed the last time get another chance.
        again = any(page["status"] == "failed" for page in document["pages"])
        if again and any(target.skip == "done" for target in job.targets):
            for target in job.targets:
                target.skip = None if target.skip == "done" else target.skip
            return True
        return self._args.report or (self._args.add and not self._added(job))

    def _show(self, jobs: list[Job], known: dict[str, dict], blocked: int) -> int:
        total = 0
        for job in jobs:
            try:
                self._open(job)
            except Problem as problem:
                self._failed.append((job.shown, str(problem)))
                continue
            finally:
                self._lock_again(job)
            old = {} if self._args.force else known.get(job.key, {})
            done = {x["number"] for x in old.get("pages", ()) if x["status"] == "done"}
            pages = len(job.numbers - done)
            total += pages
            names = ", ".join(str(target.path) for target in job.wanted)
            print(f"{job.shown}: {_count(pages, 'page')} to read → {names or 'nothing new'}")
        time_left = f", {self._left(total)}" if total else ""
        print(f"\n{_count(len(jobs), 'file')}, {_count(total, 'page')} to read{time_left}")
        return self._sum_up(blocked, quiet=True)

    def _go(self, jobs: list[Job]) -> None:
        from ocrllm.remote import pages_at_once
        from ocrllm.worker import OcrProcess, Queue

        process = None if self._read else OcrProcess()

        def may_read() -> bool:
            waiting = not self._app.is_free()
            if waiting and not self._waiting and process:
                # Two large models would not fit into the memory.
                process.close()
            self._waiting = waiting
            return not waiting

        self._store.remember("paused", "no")
        queue = Queue(
            self._store,
            self._read or process.read,
            self._home,
            lambda message: self._changed.set(),
            remote=self._settings.private,
            at_once=pages_at_once(self._settings),
            may_read=may_read,
        )
        queue.gentle = self._args.gentle
        queue.start()
        waiting, active = list(jobs), []
        number = 0
        try:
            while waiting or active:
                while waiting and len(active) < AHEAD:
                    job = waiting.pop(0)
                    try:
                        self._begin(job)
                        active.append(job)
                        queue.wake()
                    except Problem as problem:
                        self._failed.append((job.shown, str(problem)))
                        self._screen.say(f"{job.shown}: {problem}")
                        number += 1
                if not active:
                    continue
                if queue.paused:
                    self._stopped = queue.reason or "reading has stopped"
                    return
                job = active[0]
                pages = self._store.document(job.document)["pages"]
                chosen = [page for page in pages if page["number"] in job.numbers]
                if all(page["status"] in ("done", "failed") for page in chosen):
                    active.pop(0)
                    number += 1
                    self._finish(job, chosen, number, len(jobs))
                    continue
                self._report_progress(job, chosen, number + 1, len(jobs), active)
                self._changed.wait(0.5)
                self._changed.clear()
        finally:
            queue.stop()
            for job in active:
                self._lock_again(job)
            if process:
                self._screen.clear()
                process.close()
            queue.join()

    def _begin(self, job: Job) -> None:
        self._open(job)
        old = self._known().get(job.key)
        if old:
            job.document = old["id"]
            # The copy without its password may have been made anew.
            self._store.set_file(job.document, str(job.file))
        else:
            args = self._args
            job.document = self._store.add_document(
                job.key,
                str(job.file),
                args.lang,
                args.accurate,
                job.aspects,
                reader="server" if args.server else "local",
                status="cancelled",
            )
        pages = self._store.document(job.document)["pages"]
        job.fresh = {x["number"] for x in pages if x["status"] != "done"}
        self._store.choose_pages(job.document, job.numbers)

    def _report_progress(
        self, job: Job, chosen: list[dict], number: int, count: int, active: list[Job]
    ) -> None:
        done = sum(page["status"] in ("done", "failed") for page in chosen)
        text = f"[{number}/{count}] {job.source.name}  page {min(done + 1, len(chosen))}"
        text += f" of {len(chosen)}"
        if self._waiting:
            text += "  waiting until the app has finished reading"
        elif len(chosen) > 1:
            text += f"  {self._left(len(chosen) - done)} left"
        self._screen.progress(text)

    def _finish(self, job: Job, chosen: list[dict], number: int, count: int) -> None:
        good = [page for page in chosen if page["status"] == "done"]
        bad = [page for page in chosen if page["status"] == "failed"]
        for page in good:
            if page["seconds"] and page["number"] in job.fresh:
                self._learn(page["seconds"])
        if bad:
            numbers = ", ".join(str(page["number"]) for page in bad[:10])
            numbers += "…" if len(bad) > 10 else ""
            why = bad[0]["error"] or "unknown reason"
            self._failed.append((job.shown, f"could not read page {numbers}: {why}"))
        try:
            if good:
                self._write(job, chosen, number, count)
            if good and self._args.add and not self._added(job):
                self._add(job)
            if good and self._args.report:
                self._list_doubts(job)
        except BrokenPipeError:
            raise
        except (Problem, OSError, ValueError) as problem:
            self._failed.append((job.shown, str(problem)))
            self._screen.say(f"{job.shown}: {problem}")
        finally:
            self._lock_again(job)

    def _write(self, job: Job, chosen: list[dict], number: int, count: int) -> None:
        from ocrllm.pages import CannotExport, write_document

        args = self._args
        for target in job.wanted:
            # A page of its own needs no heading in a text.
            apart = not args.join_pages and (
                len(job.numbers) > 1 or target.format == "docx"
            )
            try:
                content = write_document(
                    self._store,
                    job.document,
                    job.file,
                    chosen,
                    target.format,
                    breaks=apart,
                    by_line=args.keep_lines,
                    edges=args.headers,
                    doubts=AMOUNTS.get(args.mark, 0),
                )
            except CannotExport as problem:
                empty = target.format != "pdf"
                raise Problem("no text found" if empty else str(problem)) from problem
            if args.prints:
                self._screen.clear()
                if count > 1:
                    sys.stdout.write(f"==> {job.shown} <==\n")
                sys.stdout.write(content.decode())
                sys.stdout.flush()
                self._written += 1
                continue
            _save(target.path, content)
            note = {"source": str(job.source), "look": self._look(job)}
            note["stamp"] = _stamp(target.path)
            self._store.remember(f"made:{target.path.resolve()}", json.dumps(note))
            self._written += 1
            self._screen.say(f"[{number}/{count}] {job.shown} → {target.path}")

    def _list_doubts(self, job: Job) -> None:
        from ocrllm.pages import doubtful_words

        least = 4 - AMOUNTS.get(self._args.mark, 1)
        words = [
            word
            for word in doubtful_words(self._store, job.document, least)
            if word["page"] in job.numbers
        ]
        self._screen.clear()
        print(f"{job.shown}: {_count(len(words), 'word')} to check")
        for word in words:
            print(f"  page {word['page']}: {word['text']}   in: {word['context']}")
        sys.stdout.flush()

    # The app

    def _library(self):
        from ocrllm.store import Store

        # The app may be open, and must not lose what it is doing.
        return Store(self._data / "ocrllm.db", visit=True)

    def _added(self, job: Job) -> bool:
        from ocrllm.store import Missing

        key = self._store.remembered(f"added:{job.key}")
        if not key:
            return False
        library = self._library()
        try:
            library.document(key)
            return True
        except Missing:
            return False
        finally:
            library.close()

    def _add(self, job: Job) -> None:
        name = f"{hashlib.sha256(os.urandom(16)).hexdigest()[:32]}{job.source.suffix.lower()}"
        folder = self._data / "files"
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(job.file, folder / name)
        library = self._library()
        try:
            key = library.take_document(self._store, job.document, job.source.name, name)
        except BaseException:
            (folder / name).unlink(missing_ok=True)
            raise
        finally:
            library.close()
        self._store.remember(f"added:{job.key}", key)

    def _sum_up(self, blocked: int, quiet: bool = False) -> int:
        say = self._screen.say
        if not quiet:
            printed = "printed" if self._args.prints else "written"
            say(f"{_count(self._written, 'file')} {printed}")
        if self._skipped:
            say(f"{_count(self._skipped, 'scan')} skipped, nothing new to do")
        if blocked:
            say(
                f"{_count(blocked, 'file')} left alone, because they were not made by"
                " ocrllm or have been changed since. --force replaces them"
            )
        if self._failed:
            say(f"{_count(len(self._failed), 'problem')}:")
            for name, reason in self._failed:
                say(f"  {name}: {reason}")
        if self._stopped:
            say(f"Stopped: {self._stopped}. Run the same command again to go on")
        return 1 if self._failed or self._stopped else 0


def _save(path: Path, content: bytes) -> None:
    """Writes the whole file or nothing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".ocrllm-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
        # Temporary files can be read only by their owner. Others follow the usual rule.
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(name, 0o666 & ~mask)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def main(given: list[str] | None = None, read=None, keys=None) -> int:
    args = _arguments(sys.argv[1:] if given is None else given)
    data = Path(os.environ.get("OCRLLM_DATA") or user_data_dir("OCRLLM", appauthor=False))
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    run = None
    try:
        run = Run(args, data, read, keys)
        return run.all()
    except Problem as problem:
        print(f"ocrllm: {problem}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to go on.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # Whoever reads the output, such as head, has seen enough.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    finally:
        if run:
            run.close()


if __name__ == "__main__":
    sys.exit(main())
