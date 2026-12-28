"""Command line: check, draft, ocr, correct, report, record, history,
accel, visual, approaches, certainty, tables, forget."""

import argparse
import datetime
import json
import platform
import statistics
import subprocess
import threading
import time
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import psutil

from ocrbench import accel, approaches, certainty, correct, grids, evaluate, history, requests, visual
from ocrllm.ocr import straight
from ocrllm.ocr.engines import ENGINES as SINGLE
from ocrllm.ocr.engines import PaddleEngine
from ocrllm.ocr.llama import LlamaServer
from ocrllm.ocr.models import MODELS
from ocrbench.pages import load_image, load_manifest
from ocrbench.runtimes import RUNTIMES
from ocrbench.whole import WHOLE
from ocrllm.positions import word_boxes
from ocrllm.sections import sections
from ocrllm.worker import OcrProcess, Task

ENGINES = SINGLE | WHOLE
ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "testdata" / "private" / "manifest.toml"
RESULTS = ROOT / "bench" / "results"
HISTORY = ROOT / "docs" / "results" / "history.jsonl"
CHUNK = 10


class PeakMemory:
    """Samples memory of this process and its children. Can miss GPU allocations."""

    def __enter__(self):
        self.gigabytes = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def _sample(self):
        me = psutil.Process()
        while not self._stop.wait(0.2):
            total = 0
            for process in [me, *me.children(recursive=True)]:
                try:
                    total += process.memory_info().rss
                except psutil.Error:
                    pass
            self.gigabytes = max(self.gigabytes, total / 1e9)

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join()


def code_version() -> str:
    command = ["git", "-C", str(ROOT), "describe", "--always", "--dirty"]
    return subprocess.run(command, capture_output=True, text=True).stdout.strip()


def machine() -> str:
    memory = round(psutil.virtual_memory().total / 2**30)
    command = ["sysctl", "-n", "machdep.cpu.brand_string"]
    if platform.system() != "Darwin":
        return f"{platform.processor()}, {memory} GB"
    chip = subprocess.run(command, capture_output=True, text=True).stdout.strip()
    return f"{chip}, {memory} GB"


def save(kind: str, name: str, data: dict, quiet: bool = False) -> None:
    path = RESULTS / kind / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"code": code_version(), **data}
    # Replace in one step, so that stopping a run cannot leave half a file.
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    partial.replace(path)
    if not quiet:
        print(f"saved {path}")


def load(kind: str, name: str) -> dict:
    return json.loads((RESULTS / kind / f"{name}.json").read_text("utf-8"))


def run_check(pages) -> None:
    groups = defaultdict(lambda: [0, 0])
    for page in pages:
        load_image(page)
        groups[page.language, page.kind][0] += 1
        groups[page.language, page.kind][1] += page.truth_text() is not None
    for (language, kind), (total, done) in sorted(groups.items()):
        print(f"{language:3} {kind:12} {total} pages, {done} with truth")


def run_ocr(pages, name: str, keep: bool = False) -> None:
    """keep adds the given pages to earlier results instead of replacing them."""
    earlier = keep and name in names("ocr")
    results = load("ocr", name)["pages"] if earlier else {}
    with PeakMemory() as memory:
        engine = ENGINES[name]()
        try:
            for page in pages:
                if not engine.supports(page.script):
                    continue
                image = load_image(page)
                start = time.perf_counter()
                try:
                    lines, error = engine.read(image, page.script), None
                except Exception as problem:
                    lines, error = [], f"{type(problem).__name__}: {problem}"
                seconds = time.perf_counter() - start
                results[page.id] = {
                    "lines": [asdict(line) for line in lines],
                    "seconds": seconds,
                    "error": error,
                }
                print(f"{page.id}: {len(lines)} lines, {seconds:.1f}s {error or ''}")
                save("ocr", name, {"memory_gb": memory.gigabytes, "pages": results}, True)
        finally:
            engine.close()
    save("ocr", name, {"memory_gb": memory.gigabytes, "pages": results})


def run_draft(pages, name: str) -> None:
    """Writes OCR text for a person to correct. Never overwrites a file."""
    for page in pages:
        result = load("ocr", name)["pages"].get(page.id)
        draft = page.truth.with_suffix(".draft.txt")
        if result and not page.truth.exists() and not draft.exists():
            draft.parent.mkdir(exist_ok=True)
            draft.write_text("\n".join(x["text"] for x in result["lines"]), "utf-8")
            print(f"wrote {draft}")


def ask_for_edits(runtime, lines: list[str]) -> dict:
    output, rejected, invalid, times = [], 0, 0, []
    for i in range(0, len(lines), CHUNK):
        chunk = lines[i : i + CHUNK]
        start = time.perf_counter()
        try:
            edits = correct.parse(
                runtime.ask(correct.build_prompt(chunk), correct.SCHEMA)
            )
        except Exception as problem:
            print(f"  bad answer: {type(problem).__name__}: {problem}")
            edits, invalid = [], invalid + 1
        times.append(time.perf_counter() - start)
        fixed, refused = correct.apply_edits(chunk, edits)
        output += fixed
        rejected += refused
    return {"after": output, "rejected": rejected, "invalid": invalid, "times": times}


def run_correct(pages, name: str, source: str) -> None:
    ocr = load("ocr", source)["pages"]
    results = {}
    with PeakMemory() as memory:
        runtime = RUNTIMES[name]()
        try:
            for page in pages:
                truth = page.truth_text()
                # Text-only correction is not used for handwriting (spec 3.3).
                if truth is None or page.kind != "print" or page.id not in ocr:
                    continue
                noisy = [x["text"] for x in ocr[page.id]["lines"]]
                clean = [x for x in truth.splitlines() if x.strip()]
                results[page.id] = {
                    "noisy": {"before": noisy, **ask_for_edits(runtime, noisy)},
                    "clean": {"before": clean, **ask_for_edits(runtime, clean)},
                }
                print(f"{page.id}: done")
        finally:
            runtime.close()
    data = {"memory_gb": memory.gigabytes, "source": source, "pages": results}
    save("correct", f"{name}--{source}", data)


def run_accel(pages, runtimes: list[str], rounds: int) -> None:
    """Uses the first lines of printed pages, as read by the best saved engine."""
    samples = []
    for source, language in (
        ("ppocr5", "en"),
        ("nuqta-small-lines", "ar"),
        ("ppocr5", "el"),
        ("ppocr6", "ja"),
    ):
        found = load("ocr", source)["pages"]
        chosen = [
            p
            for p in pages
            if p.language == language
            and p.kind == "print"
            and p.truth_text()
            and p.id in found
        ]
        for page in chosen[:2]:
            lines = [x["text"] for x in found[page.id]["lines"]]
            samples.append(
                {
                    "language": language,
                    "script": page.script,
                    "lines": lines[2 : 2 + CHUNK],
                    "truth": page.truth_text(),
                }
            )
    results = []
    for number in range(rounds):
        # Reverse every second round, so that no runtime always goes first.
        for name in runtimes if number % 2 == 0 else reversed(runtimes):
            results.append(accel.run_round(name, RUNTIMES[name], samples))
            save("accel", "-vs-".join(runtimes), {"rounds": results}, True)
            print(f"round {number + 1}: {name} done")
            for answer in results[-1]["answers"]:
                if answer["error"]:
                    print(f"  {answer['language']}: {answer['error']}")
    print(table(accel.HEADERS, accel.summary(results)))


VISUAL_SOURCES = {
    ("el", "print"): "ppocr5",
    ("ja", "print"): "ppocr6",
    ("ar", "print"): "nuqta-small-lines",
    ("en", "handwritten"): "ppocr6",
    ("de", "handwritten"): "ppocr6",
    ("tr", "handwritten"): "ppocr6",
}


def run_visual(pages, model: str, count: int) -> None:
    """Checks the least certain lines against their image."""
    results = []
    server = LlamaServer(*MODELS[model].fetch())
    try:
        for (language, kind), source in VISUAL_SOURCES.items():
            found = load("ocr", source)["pages"]
            chosen = [
                p
                for p in pages
                if (p.language, p.kind) == (language, kind)
                and p.truth_text()
                and p.id in found
            ]
            for page in chosen[:2]:
                image = load_image(page)
                for line in visual.pick(found[page.id]["lines"], count):
                    for hint in (True, False):
                        answer = visual.check_line(server, image, line, hint)
                        score = visual.judge(
                            line["text"], answer["text"], page.truth_text(), page.script
                        )
                        results.append(
                            {
                                "language": language,
                                "kind": kind,
                                "page": page.id,
                                "hint": hint,
                                "before": line["text"],
                                **answer,
                                **score,
                            }
                        )
                save("visual", model, {"results": results}, True)
                print(f"{page.id}: done")
    finally:
        server.close()
    groups = defaultdict(list)
    for item in results:
        shown = "with OCR text" if item["hint"] else "image only"
        groups[item["language"], item["kind"], shown].append(item)
    rows = []
    for key, items in sorted(groups.items()):
        verdicts = [visual.verdict(x) for x in items]
        length = sum(x["length"] for x in items)
        rows.append(
            [
                *key,
                str(len(items)),
                f"{sum(x['errors_before'] for x in items) / length:.1%}",
                f"{sum(x['errors_after'] for x in items) / length:.1%}",
                str(verdicts.count("improved")),
                str(verdicts.count("damaged")),
                f"{statistics.median(x['seconds'] for x in items):.1f}",
                str(sum(x["error"] is not None for x in items)),
            ]
        )
    head = "Language|Kind|Shown|Lines|Errors before|Errors after|Improved|Damaged"
    print(table(f"{head}|Seconds per line|Failed".split("|"), rows))


def run_approaches(pages, model: str, every: bool = False) -> None:
    """Runs OCR and both corrections. The one-pass texts come from saved results.

    every shows all lines to the model again, not only the doubtful ones.
    """
    target = f"{model}-every-line" if every else model
    whole = load("ocr", f"{model}-page")["pages"]
    done = load("approaches", target)["pages"] if target in names("approaches") else {}
    engines = {version: PaddleEngine(version) for version in (5, 6)}
    server = LlamaServer(*MODELS[f"{model}-vision"].fetch())
    writer = SimpleNamespace(ask=lambda prompt, schema: server.ask(prompt, None, schema))
    try:
        for page in pages:
            if not page.truth_text() or page.id in done or page.id not in whole:
                continue
            start = time.perf_counter()
            image = load_image(page)
            engine = engines[approaches.reader(page.language, page.kind)]
            angle = straight.find_angle(image, engines[5].loaded, page.script)
            image = straight.turn(image, angle)
            script = page.script if engine.supports(page.script) else "latin"
            found = [x for x in engine.read(image, script) if x.text.strip()]
            read = time.perf_counter() - start
            before = [x.text for x in found]
            text = ask_for_edits(writer, before)
            checked, times, failed = list(before), 0.0, 0
            doubtful = [
                i
                for i, x in enumerate(found)
                if every or (x.confidence or 0) < approaches.DOUBTFUL
            ]
            for index in doubtful:
                answer = visual.check_line(server, image, asdict(found[index]), True)
                times += answer["seconds"]
                failed += answer["error"] is not None
                checked[index] = approaches.accept(before[index], answer["text"])
            done[page.id] = {
                "ocr": {"lines": before, "seconds": read},
                "text": {
                    "lines": text["after"],
                    "seconds": read + sum(text["times"]),
                    "invalid": text["invalid"],
                },
                "scan": {
                    "lines": checked,
                    "seconds": read + times,
                    "doubtful": len(doubtful),
                    "failed": failed,
                },
                "llm": {
                    "lines": [x["text"] for x in whole[page.id]["lines"]],
                    "seconds": whole[page.id]["seconds"],
                },
            }
            save("approaches", target, {"pages": done}, True)
            scores = approaches.score(page, done[page.id])
            shown = "  ".join(f"{k} {v['cer']:.1%} {v['seconds']:.0f}s" for k, v in scores.items())
            print(f"{page.id}: {shown}  ({len(doubtful)} of {len(found)} checked)", flush=True)
    finally:
        server.close()
    rows = [
        [
            row["language"],
            row["kind"],
            approaches.NAMES[row["approach"]],
            str(row["pages"]),
            *(f"{row[k]:.1%}" for k in ("cer", "worst", "bag_error", "lost", "added")),
            f"{row['seconds']:.0f}",
            str(row["best"]),
        ]
        for row in approaches.summary(pages, done)
    ]
    head = "Language|Kind|Approach|Pages|Errors|Worst|Any order|Lost|Added|Seconds|Best on"
    print(table(head.split("|"), rows))


def run_tables() -> None:
    """Reads the table pages as the app does, and scores their rows and columns."""
    process = OcrProcess()
    rows = []
    try:
        for file, truth in grids.load(MANIFEST.parent / "tables"):
            result = process.read(Task(file, 1, "auto", "mixed"))
            lines = [
                line
                | {"id": index, "role": "text"}
                | {
                    "words": word_boxes(
                        line["text"],
                        line["text"],
                        line["polygon"],
                        "latin",
                        False,
                        line["marks"],
                    )
                }
                for index, line in enumerate(result["lines"])
            ]
            known = {line["id"]: line for line in lines}
            for section in sections(lines, result["aspect"]):
                if not section["table"]:
                    continue
                own = [x for x in lines if x["block"] == section["block"]]
                xs, ys = zip(*(p for x in own for p in x["polygon"]), strict=True)
                true = grids.true_pairs(truth, (min(xs), min(ys), max(xs), max(ys)))
                found = grids.found_pairs(section["table"], known)
                right, complete = grids.score(found, true)
                size = f"{len(section['table']['rows'])} x {section['table']['columns']}"
                rows.append(
                    [file.stem, size, f"{right:.0%}", f"{complete:.0%}", str(len(true))]
                )
    finally:
        process.close()
    print(table("Page|Rows x columns|Right|Complete|Pairs".split("|"), rows))


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [headers, ["---"] * len(headers), *rows]
    return "\n".join("| " + " | ".join(row) + " |" for row in lines)


def names(kind: str) -> list[str]:
    return sorted(path.stem for path in (RESULTS / kind).glob("*.json"))


def score_ocr(pages) -> list[dict]:
    scored = {page.id: page for page in pages if page.truth_text()}
    rows = []
    for name in names("ocr"):
        data = load("ocr", name)
        groups = defaultdict(list)
        for page_id, result in data["pages"].items():
            if page := scored.get(page_id):
                groups[page.language, page.kind].append((page, result))
        for (language, kind), items in sorted(groups.items()):
            scores = [
                evaluate.score_page(r["lines"], p.truth_text(), p.script)
                for p, r in items
            ]
            rows.append(
                {
                    "language": language,
                    "kind": kind,
                    "engine": name,
                    "pages": len(items),
                    "cer": statistics.median(s["cer"] for s in scores),
                    "worst_cer": max(s["cer"] for s in scores),
                    "order_free": statistics.median(s["bag_error"] for s in scores),
                    "seconds": statistics.median(r["seconds"] for _, r in items),
                    "memory_gb": data["memory_gb"],
                    "failed": sum(r["error"] is not None for _, r in items),
                    "test_set": history.test_set_id([p for p, _ in items]),
                    "code": data.get("code", "unknown"),
                }
            )
    return sorted(rows, key=lambda r: (r["language"], r["kind"], r["cer"]))


def run_record(pages, version: str, note: str) -> None:
    history.append(
        HISTORY,
        {
            "version": version,
            "date": datetime.date.today().isoformat(),
            "note": note,
            "machine": machine(),
            "rows": score_ocr(pages),
        },
    )
    print(f"recorded {version}")


def show_history(old: str | None, new: str | None) -> str:
    records = history.read(HISTORY)
    listing = [[r["version"], r["date"], r["machine"], r["note"]] for r in records]
    text = table(["Version", "Date", "Computer", "What changed"], listing)
    by_name = {r["version"]: r for r in records}
    if len(records) < 2 and not (old and new):
        return text
    before = by_name[old] if old else records[-2]
    after = by_name[new] if new else records[-1]
    head = "Language|Kind|Engine|Measure|" + before["version"] + "|" + after["version"]
    return (
        text
        + "\n\n"
        + table(f"{head}|Change".split("|"), history.compare(before, after))
    )


def report(pages) -> str:
    scored = {page.id: page for page in pages if page.truth_text()}
    ocr_rows, flag_rows, fix_rows = [], [], []
    for row in score_ocr(pages):
        ocr_rows.append(
            [
                row["language"],
                row["kind"],
                row["engine"],
                str(row["pages"]),
                f"{row['cer']:.1%}",
                f"{row['worst_cer']:.1%}",
                f"{row['order_free']:.1%}",
                f"{row['seconds']:.1f}",
                f"{row['memory_gb']:.1f}",
                str(row["failed"]),
            ]
        )
    for name in names("ocr"):
        data = load("ocr", name)
        if not name.startswith("ppocr"):
            continue
        for other in [None, *(n for n in names("ocr") if n != name)]:
            second = load("ocr", other)["pages"] if other else {}
            for threshold in (0.8, 0.9, 0.95, 0.98):
                total = defaultdict(int)
                for page_id, result in data["pages"].items():
                    page = scored.get(page_id)
                    if page is None or (other and page_id not in second):
                        continue
                    text = (
                        "\n".join(x["text"] for x in second[page_id]["lines"])
                        if other
                        else None
                    )
                    stats = evaluate.flag_stats(
                        result["lines"], page.truth_text(), page.script, threshold, text
                    )
                    for key, value in stats.items():
                        total[key] += value
                if total["wrong"] + total["right"]:
                    flag_rows.append(
                        [
                            name,
                            other or "none",
                            str(threshold),
                            f"{total['wrong_missed']}/{total['wrong']}",
                            f"{total['right_flagged']}/{total['right']}",
                        ]
                    )
    for name in names("correct"):
        data = load("correct", name)
        for mode in ("noisy", "clean"):
            total, times = defaultdict(int), []
            for page_id, result in data["pages"].items():
                if (page := scored.get(page_id)) is None:
                    continue
                run = result[mode]
                stats = evaluate.correction_stats(
                    run["before"], run["after"], page.truth_text(), page.script
                )
                for key, value in stats.items():
                    total[key] += value
                total["lines"] += len(run["before"])
                total["rejected"] += run["rejected"]
                total["invalid"] += run["invalid"]
                times += run["times"]
            if times:
                keys = ("lines", "improved", "damaged", "rejected", "invalid")
                fix_rows.append(
                    [
                        name,
                        mode,
                        *(str(total[key]) for key in keys),
                        f"{statistics.median(times):.1f}",
                        f"{data['memory_gb']:.1f}",
                    ]
                )
    ocr_head = "Language|Kind|Engine|Pages|Median CER|Worst CER|Order-free error"
    ocr_head += "|Seconds per page|Memory GB|Failed"
    flag_head = "Engine|Second engine|Threshold|Wrong lines missed|Right lines flagged"
    fix_head = "Runtime and source|Input|Lines|Improved|Damaged|Rejected edits"
    fix_head += "|Bad answers|Seconds per 10 lines|Memory GB"
    return "\n\n".join(
        [
            "# Model comparison results",
            "## OCR",
            table(ocr_head.split("|"), ocr_rows),
            "## Flags",
            table(flag_head.split("|"), flag_rows),
            "## Correction",
            table(fix_head.split("|"), fix_rows),
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="ocrbench")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    read = commands.add_parser("ocr")
    read.add_argument("engine", choices=ENGINES)
    read.add_argument("--only", nargs="+", help="page ids, or how they start")
    commands.add_parser("draft").add_argument("engine", choices=ENGINES)
    fix = commands.add_parser("correct")
    fix.add_argument("runtime", choices=RUNTIMES)
    fix.add_argument("--source", choices=ENGINES, required=True)
    commands.add_parser("report").add_argument("output", type=Path)
    speed = commands.add_parser("accel")
    speed.add_argument("runtimes", nargs="+", choices=RUNTIMES)
    speed.add_argument("--rounds", type=int, default=2)
    talk = commands.add_parser("requests")
    talk.add_argument("model", choices=MODELS)
    look = commands.add_parser("visual")
    look.add_argument("model", choices=MODELS)
    look.add_argument("--count", type=int, default=4)
    several = commands.add_parser("approaches")
    several.add_argument("model", choices=["qwen"], default="qwen", nargs="?")
    several.add_argument("--every-line", action="store_true")
    several.add_argument("--only", nargs="+", help="page ids, or how they start")
    commands.add_parser("certainty")
    commands.add_parser("tables")
    record = commands.add_parser("record")
    record.add_argument("version")
    record.add_argument("note")
    past = commands.add_parser("history")
    past.add_argument("old", nargs="?")
    past.add_argument("new", nargs="?")
    commands.add_parser("forget").add_argument("model", choices=MODELS)
    args = parser.parse_args()

    if args.command == "forget":
        print(f"freed {MODELS[args.model].forget() / 1e9:.1f} GB")
        return
    if args.command == "requests":
        server = LlamaServer(MODELS[args.model].fetch()[0])
        try:
            results = requests.run(server)
        finally:
            server.close()
        save("requests", args.model, {"results": results})
        for item in results:
            if not item["good"]:
                print(f"  wrong: {item['request']} -> {item['plan']}")
        print(f"{args.model}: {requests.summary(results)}")
        return
    if args.command == "tables":
        run_tables()
        return
    if args.command == "history":
        print(show_history(args.old, args.new))
        return

    pages = load_manifest(MANIFEST)
    if args.command == "check":
        run_check(pages)
    elif args.command == "ocr":
        if args.only:
            pages = [p for p in pages if p.id.startswith(tuple(args.only))]
        run_ocr(pages, args.engine, keep=bool(args.only))
    elif args.command == "draft":
        run_draft(pages, args.engine)
    elif args.command == "correct":
        run_correct(pages, args.runtime, args.source)
    elif args.command == "visual":
        run_visual(pages, args.model, args.count)
    elif args.command == "certainty":
        known = "pages" in names("certainty")
        done = load("certainty", "pages")["pages"] if known else {}
        certainty.collect(
            pages, done, lambda x: save("certainty", "pages", {"pages": x}, True)
        )
    elif args.command == "approaches":
        if args.only:
            pages = [p for p in pages if p.id.startswith(tuple(args.only))]
        run_approaches(pages, args.model, args.every_line)
    elif args.command == "accel":
        run_accel(pages, args.runtimes, args.rounds)
    elif args.command == "record":
        run_record(pages, args.version, args.note)
    else:
        args.output.write_text(report(pages), "utf-8")
        print(f"wrote {args.output}")
