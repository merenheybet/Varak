"""Keeps one line of results per version and compares versions."""

import hashlib
import json
from pathlib import Path

from ocrbench import metrics

# Lower is better for all of these.
MEASURES = {"cer": "Median CER", "seconds": "Seconds per page"}


def test_set_id(pages) -> str:
    """Changes when the pages, their correct text or the scoring rules change."""
    digest = hashlib.sha256(Path(metrics.__file__).read_bytes())
    for page in sorted(pages, key=lambda page: page.id):
        digest.update(f"\0{page.id}\0{page.truth_text()}".encode())
    return digest.hexdigest()[:12]


def append(path: Path, record: dict) -> None:
    if any(old["version"] == record["version"] for old in read(path)):
        raise ValueError(f"version {record['version']!r} is already recorded")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def _key(row: dict) -> tuple[str, str, str]:
    return row["language"], row["kind"], row["engine"]


def _change(measure: str, old: dict, new: dict, same_machine: bool) -> str:
    if measure == "cer" and old["test_set"] != new["test_set"]:
        return "not comparable (test pages or scoring changed)"
    if measure == "seconds" and not same_machine:
        return "not comparable (different computer)"
    before, after = old[measure], new[measure]
    if measure == "cer":
        points = (after - before) * 100
        return "same" if abs(points) < 0.05 else f"{points:+.1f} points"
    return f"{after / before - 1:+.0%}" if before else "n/a"


def compare(old: dict, new: dict) -> list[list[str]]:
    """One row per engine, language and measure that both versions contain."""
    earlier = {_key(row): row for row in old["rows"]}
    same_machine = old["machine"] == new["machine"]
    result = []
    for row in new["rows"]:
        if (before := earlier.get(_key(row))) is None:
            continue
        for measure, title in MEASURES.items():
            form = "{:.1%}" if measure == "cer" else "{:.1f}"
            result.append(
                [
                    *_key(row),
                    title,
                    form.format(before[measure]),
                    form.format(row[measure]),
                    _change(measure, before, row, same_machine),
                ]
            )
    return result
