"""Puts recognised lines into reading order using their positions."""

import statistics
from dataclasses import dataclass
from typing import Any

# Fewer lines than this side by side are not treated as columns.
_COLUMN_LINES = 4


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


def _rows(boxes: list[_Box], right_to_left: bool) -> list[_Box]:
    side = (lambda b: -b.right) if right_to_left else (lambda b: b.left)
    return [
        b for row in _group(boxes, "top", "bottom") for b in sorted(row, key=side)
    ]


def _is_columns(left: list[_Box], right: list[_Box]) -> bool:
    """True for two real columns: several lines each, side by side."""
    if min(len(left), len(right)) < _COLUMN_LINES:
        return False
    top = max(min(b.top for b in left), min(b.top for b in right))
    bottom = min(max(b.bottom for b in left), max(b.bottom for b in right))
    tallest = max(max(b.bottom for b in s) - min(b.top for b in s) for s in (left, right))
    # Text columns have lines of similar length. Scattered notes do not.
    even = all(
        statistics.median(b.width for b in s)
        > 0.7 * (max(b.right for b in s) - min(b.left for b in s))
        for s in (left, right)
    )
    return even and bottom - top > 0.5 * tallest


def _split(boxes: list[_Box], x: float) -> list[tuple[list[_Box], list[_Box] | None]]:
    """Cuts at x. Boxes that cross x end one stretch of columns and start another.

    Returns parts from top to bottom: (left, right) for columns, or (boxes, None).
    """
    crossing = sorted((b for b in boxes if b.left < x < b.right), key=lambda b: b.top)
    stretches: list[list[_Box]] = [[] for _ in range(len(crossing) + 1)]
    for box in boxes:
        if not box.left < x < box.right:
            middle = (box.top + box.bottom) / 2
            above = sum((c.top + c.bottom) / 2 < middle for c in crossing)
            stretches[above].append(box)
    parts: list[tuple[list[_Box], list[_Box] | None]] = []
    for index, stretch in enumerate(stretches):
        left = [b for b in stretch if b.right <= x]
        right = [b for b in stretch if b.left >= x]
        if _is_columns(left, right):
            parts.append((left, right))
        elif stretch:
            parts.append((stretch, None))
        if index < len(crossing):
            parts.append(([crossing[index]], None))
    # Join neighbouring parts without columns, so that rows are kept together.
    joined: list[tuple[list[_Box], list[_Box] | None]] = []
    for part, right in parts:
        if right is None and joined and joined[-1][1] is None:
            joined[-1] = (joined[-1][0] + part, None)
        else:
            joined.append((part, right))
    return joined


def _read(boxes: list[_Box], right_to_left: bool) -> list[_Box]:
    best, covered = None, 0
    for x in sorted({b.right + 1e-6 for b in boxes}):
        parts = _split(boxes, x)
        inside = sum(len(a) + len(b) for a, b in parts if b is not None)
        if inside > covered:
            best, covered = parts, inside
    if best is None:
        return _rows(boxes, right_to_left)
    result = []
    for left, right in best:
        if right is None:
            # This part may have columns of its own, at another position.
            result += _read(left, right_to_left)
        else:
            for column in (right, left) if right_to_left else (left, right):
                result += _read(column, right_to_left)
    return result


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
    return [box.line for box in _read(boxes, right_to_left=script == "arabic")]
