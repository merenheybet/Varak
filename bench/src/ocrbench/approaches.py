"""Compares OCR with an LLM behind it to an LLM that reads the page by itself."""

import statistics
from collections import defaultdict

from rapidfuzz.distance import Levenshtein

from ocrbench.evaluate import score_page
from ocrbench.metrics import normalize

# Lines below this confidence are shown to the model again. Chosen before the first run.
DOUBTFUL = 0.9
# The PP-OCR version for each kind of page. The LLM is not involved in this choice.
READER = {"ja": 6, "tr": 6}
NAMES = {
    "ocr": "OCR only",
    "text": "OCR + LLM, text only",
    "scan": "OCR + LLM, doubtful lines with the scan",
    "llm": "LLM only, one pass",
}


def reader(language: str, kind: str) -> int:
    return 6 if kind == "handwritten" else READER.get(language, 5)


def accept(before: str, after: str) -> str:
    """Keeps the OCR text if the model left out a part of the line, or added a lot."""
    after = " ".join(after.split())
    fits = 0.8 * len(before) <= len(after) <= 1.5 * len(before) + 5
    return after if fits else before


def lost_and_added(text: str, truth: str, script: str) -> tuple[float, float]:
    """Missing and additional letters, as shares of the page's text."""
    text, truth = normalize(text, script), normalize(truth, script)
    steps = Levenshtein.editops(truth, text)
    lost = sum(step.tag == "delete" for step in steps)
    added = sum(step.tag == "insert" for step in steps)
    return lost / len(truth), added / len(truth)


def score(page, result: dict) -> dict:
    """Error rate and seconds of each approach for one page."""
    truth = page.truth_text()
    scores = {}
    for name in NAMES:
        lines = result[name]["lines"]
        lost, added = lost_and_added("\n".join(lines), truth, page.script)
        scores[name] = {
            **score_page([{"text": x} for x in lines], truth, page.script),
            "lost": lost,
            "added": added,
            "seconds": result[name]["seconds"],
        }
    return scores


def summary(pages, results: dict) -> list[dict]:
    """Medians per language and kind of page, and which approach was best how often."""
    groups = defaultdict(list)
    for page in pages:
        if page.id in results:
            groups[page.language, page.kind].append(score(page, results[page.id]))
    rows = []
    for (language, kind), items in sorted(groups.items()):
        for name in NAMES:
            own = [item[name] for item in items]
            best = sum(
                item[name]["cer"] <= min(x["cer"] for x in item.values()) + 1e-9
                for item in items
            )
            rows.append(
                {"language": language, "kind": kind, "approach": name}
                | {"pages": len(items), "best": best}
                | {
                    key: statistics.median(x[key] for x in own)
                    for key in ("cer", "bag_error", "lost", "added", "seconds")
                }
                | {"worst": max(x["cer"] for x in own)}
            )
    return rows
