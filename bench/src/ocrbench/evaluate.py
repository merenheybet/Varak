"""Turns raw results into numbers."""

from dataclasses import asdict, dataclass

from ocrbench.metrics import bag_error, cer, normalize, substring_distance


def score_page(lines: list[dict], truth: str, script: str) -> dict:
    text = normalize("\n".join(line["text"] for line in lines), script)
    truth = normalize(truth, script)
    return {"cer": cer(text, truth), "bag_error": bag_error(text, truth)}


@dataclass
class FlagStats:
    wrong: int = 0
    wrong_missed: int = 0
    right: int = 0
    right_flagged: int = 0


def flag_stats(
    lines: list[dict], truth: str, script: str, threshold: float, other: str | None
) -> dict:
    """Flags lines with low confidence, or that a second engine read differently."""
    truth = normalize(truth, script)
    other = None if other is None else normalize(other, script)
    stats = FlagStats()
    for line in lines:
        text = normalize(line["text"], script)
        if not text:
            continue
        low = line["confidence"] is not None and line["confidence"] < threshold
        flagged = low or (other is not None and text not in other)
        if text in truth:
            stats.right += 1
            stats.right_flagged += flagged
        else:
            stats.wrong += 1
            stats.wrong_missed += not flagged
    return asdict(stats)


def correction_stats(
    before: list[str], after: list[str], truth: str, script: str
) -> dict:
    """Counts lines the LLM brought closer to the truth and lines it damaged."""
    truth = normalize(truth, script)
    counts = {"improved": 0, "damaged": 0, "changed": 0}
    for old, new in zip(before, after, strict=True):
        old, new = normalize(old, script), normalize(new, script)
        if old == new:
            continue
        difference = substring_distance(new, truth) - substring_distance(old, truth)
        counts["changed"] += 1
        counts["improved"] += difference < 0
        counts["damaged"] += difference > 0
    return counts
