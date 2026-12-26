"""Puts recognised lines into reading order using their positions."""

import statistics
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class _Box:
    line: Any
    left: float
    right: float
    top: float
    bottom: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top


def _box(line, aspect: float) -> _Box:
    # Polygons are fractions of the page, so undo its shape before comparing sides.
    xs = [x * aspect for x, _ in line.polygon]
    ys = [y for _, y in line.polygon]
    return _Box(line, min(xs), max(xs), min(ys), max(ys))


def _group(boxes: list[_Box], start: str, end: str) -> list[list[_Box]]:
    """Groups boxes that share most of their extent with the group's latest box."""
    groups: list[list[_Box]] = []
    for box in sorted(boxes, key=lambda b: getattr(b, start) + getattr(b, end)):
        low, high = getattr(box, start), getattr(box, end)
        if groups:
            last = groups[-1][-1]
            before, after = getattr(last, start), getattr(last, end)
            shared = min(high, after) - max(low, before)
            if shared > 0.5 * min(high - low, after - before):
                groups[-1].append(box)
                continue
        groups.append([box])
    return groups


def reading_order(lines: list, aspect: float, script: str) -> list:
    """aspect is page width divided by page height."""
    if len(lines) < 2:
        return list(lines)
    boxes = [_box(line, aspect) for line in lines]
    vertical = script == "japanese" and statistics.median(
        box.height / max(box.width, 1e-9) for box in boxes
    ) > 1.5
    if vertical:
        columns = reversed(_group(boxes, "left", "right"))
        return [b.line for column in columns for b in sorted(column, key=lambda b: b.top)]
    rows = _group(boxes, "top", "bottom")
    if script == "arabic":
        return [b.line for row in rows for b in sorted(row, key=lambda b: -b.right)]
    return [b.line for row in rows for b in sorted(row, key=lambda b: b.left)]
