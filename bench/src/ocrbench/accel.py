"""Compares LLM runtimes on the same prompts, in alternating rounds."""

import re
import statistics
import subprocess
import threading
import time
from collections import defaultdict

import psutil

from ocrbench import correct, evaluate


class SystemLoad:
    """Samples GPU load and free memory. GPU load is only available on macOS."""

    def __enter__(self):
        self.gpu: list[int] = []
        self.free_gb = psutil.virtual_memory().available / 1e9
        self.swap_start = psutil.swap_memory().sout
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def _sample(self):
        while not self._stop.wait(0.5):
            self.free_gb = min(self.free_gb, psutil.virtual_memory().available / 1e9)
            try:
                command = ["ioreg", "-r", "-c", "IOAccelerator", "-d", "1"]
                text = subprocess.run(command, capture_output=True, text=True).stdout
            except OSError:
                continue
            if found := re.search(r'"Device Utilization %"=(\d+)', text):
                self.gpu.append(int(found[1]))

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join()
        self.swapped_gb = (psutil.swap_memory().sout - self.swap_start) / 1e9


def run_round(name: str, make_runtime, samples: list[dict]) -> dict:
    """Each sample has lines, truth, script and language."""
    start = time.perf_counter()
    with SystemLoad() as loading:
        runtime = make_runtime()
    load_seconds = time.perf_counter() - start
    answers = []
    try:
        with SystemLoad() as load:
            for sample in samples:
                start = time.perf_counter()
                error, edits = None, []
                try:
                    prompt = correct.build_prompt(sample["lines"])
                    edits = correct.parse(runtime.ask(prompt, correct.SCHEMA))
                except Exception as problem:
                    error = f"{type(problem).__name__}: {problem}"[:300]
                seconds = time.perf_counter() - start
                after, rejected = correct.apply_edits(sample["lines"], edits)
                answers.append(
                    {
                        "language": sample["language"],
                        "seconds": seconds,
                        "error": error,
                        "rejected": rejected,
                        "after": after,
                        **evaluate.correction_stats(
                            sample["lines"], after, sample["truth"], sample["script"]
                        ),
                    }
                )
    finally:
        runtime.close()
    return {
        "runtime": name,
        "load_seconds": load_seconds,
        "gpu_percent": statistics.mean(load.gpu) if load.gpu else None,
        "lowest_free_gb": min(loading.free_gb, load.free_gb),
        "swapped_gb": loading.swapped_gb + load.swapped_gb,
        "answers": answers,
    }


def summary(rounds: list[dict]) -> list[list[str]]:
    by_name = defaultdict(list)
    for item in rounds:
        by_name[item["runtime"]].append(item)
    rows = []
    for name, items in by_name.items():
        answers = [a for item in items for a in item["answers"]]
        gpu = [i["gpu_percent"] for i in items if i["gpu_percent"] is not None]
        rows.append(
            [
                name,
                str(len(items)),
                f"{statistics.median(i['load_seconds'] for i in items):.1f}",
                " / ".join(
                    f"{statistics.median(a['seconds'] for a in i['answers']):.1f}"
                    for i in items
                ),
                f"{statistics.mean(gpu):.0f}%" if gpu else "n/a",
                f"{min(i['lowest_free_gb'] for i in items):.1f}",
                str(sum(a["improved"] for a in answers)),
                str(sum(a["damaged"] for a in answers)),
                str(sum(a["rejected"] for a in answers)),
                str(sum(a["error"] is not None for a in answers)),
            ]
        )
    return rows


HEADERS = [
    "Runtime",
    "Rounds",
    "Load s",
    "Seconds per 10 lines, by round",
    "GPU load",
    "Lowest free memory GB",
    "Improved",
    "Damaged",
    "Rejected",
    "Failed",
]
