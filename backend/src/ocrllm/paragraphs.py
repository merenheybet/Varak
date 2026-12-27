"""Joins lines into paragraphs for the full text view."""

import re
import statistics
from collections import Counter
from collections.abc import Callable


def group(lines: list[dict]) -> list[list[int]]:
    """Returns lists of line ids. lines are in reading order."""
    if not lines:
        return []
    boxes = []
    for line in lines:
        xs, ys = zip(*line["polygon"], strict=True)
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    direction = Counter(line["direction"] for line in lines).most_common(1)[0][0]
    vertical = direction == "vertical"
    # Along the line, and across from line to line.
    if vertical:
        sides = [(b[1], b[3], 1 - b[2], 1 - b[0]) for b in boxes]
    elif direction == "rtl":
        sides = [(1 - b[2], 1 - b[0], b[1], b[3]) for b in boxes]
    else:
        sides = [(b[0], b[2], b[1], b[3]) for b in boxes]
    height = statistics.median(s[3] - s[2] for s in sides)
    result = [[lines[0]["id"]]]
    for index in range(1, len(lines)):
        (start, end, top, bottom), before = sides[index], sides[index - 1]
        gap = top - before[3]
        same_row = min(bottom, before[3]) - max(top, before[2]) > 0.5 * height
        new_column = top < before[2] - height
        indented = start > before[0] + 1.2 * height and end > before[1] - 2 * height
        ended_short = before[1] < end - 6 * height
        if not same_row and (gap > 0.9 * height or new_column or indented or ended_short):
            result.append([])
        result[-1].append(lines[index]["id"])
    return result


def joins_next(text: str, following: str) -> bool:
    """True if the line ends with a hyphen that only splits a word."""
    return (
        len(text) > 1
        and text[-1] in "-\u2010\u00ad"
        and text[-2].isalpha()
        and following[:1].islower()
    )


# These words are joined to the next one by a hyphen that belongs there.
_COMPOUNDS = {"self", "well", "half", "cross"}


def keeps_hyphen(text: str, following: str, occurs: Callable[[str], bool]) -> bool:
    """True if a word split at its hyphen is written with that hyphen anyway.

    Such as "well-developed". occurs tells if a word stands elsewhere in the document,
    which is the best evidence of how its author writes it.
    """
    head = re.search(r"[\w-]+$", text[:-1])
    tail = re.match(r"\w+", following)
    if not head or not tail:
        return False
    if occurs(head.group() + tail.group()):
        return False
    return (
        occurs(f"{head.group()}-{tail.group()}") or head.group().lower() in _COMPOUNDS
    )
