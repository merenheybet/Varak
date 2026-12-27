"""Gives accurate page text the line positions found by another engine."""

import math

from rapidfuzz.distance import Levenshtein

from ocrbench.metrics import normalize

# How much a line's length may differ from what its size on the page suggests.
_LENGTH_WEIGHT = 0.1
# Reward for ending a line where the page text has a line break.
_BREAK_BONUS = 2.0


def _units(text: str, script: str) -> list[tuple[str, bool]]:
    """Pieces that may not be split, and whether a line break follows each."""
    result = []
    for row in text.splitlines():
        pieces = list("".join(row.split())) if script == "japanese" else row.split()
        result += [(piece, False) for piece in pieces]
        if pieces:
            result[-1] = (pieces[-1], True)
    return result


def _length(polygon: list[list[float]], aspect: float, vertical: bool) -> float:
    xs = [x * aspect for x, _ in polygon]
    ys = [y for _, y in polygon]
    return max(ys) - min(ys) if vertical else max(xs) - min(xs)


def align(lines: list, text: str, script: str, aspect: float) -> list[str]:
    """Splits text into one part per line, in reading order. Keeps every word.

    lines need a polygon and a rough text. A part is empty if no text fits.
    """
    units = _units(text, script)
    if not lines or not units:
        return [""] * len(lines)
    joiner = "" if script == "japanese" else " "
    count = len(units)
    plain = [normalize(piece, script) for piece, _ in units]
    # start[k] is where unit k begins in the joined plain text.
    start = [0]
    for piece in plain:
        start.append(start[-1] + len(piece) + (len(joiner) if piece else 0))
    joined = "".join(piece + joiner if piece else "" for piece in plain)

    tall = sum(
        _length(x.polygon, aspect, True) > _length(x.polygon, aspect, False)
        for x in lines
    )
    vertical = script == "japanese" and tall > len(lines) / 2
    sizes = [_length(x.polygon, aspect, vertical) for x in lines]
    per_size = start[-1] / sum(sizes)
    rough = [normalize(x.text, script) for x in lines]

    # best[k]: lowest cost with the lines so far covering the first k units.
    best = [0.0] + [math.inf] * count
    choices = []
    for index, size in enumerate(sizes):
        expected = size * per_size
        longest = max(2.0 * expected, 2.0 * len(rough[index]), 12)
        following = [math.inf] * (count + 1)
        choice = [0] * (count + 1)
        for begin in range(count + 1):
            if best[begin] == math.inf:
                continue
            for end in range(begin, count + 1):
                length = start[end] - start[begin]
                if length > longest and end > begin + 1:
                    break
                part = joined[start[begin] : start[end]].strip()
                cost = best[begin] + Levenshtein.distance(rough[index], part)
                cost += _LENGTH_WEIGHT * abs(len(part) - expected)
                if end > begin and units[end - 1][1]:
                    cost -= _BREAK_BONUS
                if cost < following[end]:
                    following[end], choice[end] = cost, begin
        best = following
        choices.append(choice)
    if best[count] == math.inf:
        raise ValueError("the text is far too long for these lines")

    parts, end = [], count
    for choice in reversed(choices):
        begin = choice[end]
        parts.append(joiner.join(piece for piece, _ in units[begin:end]))
        end = begin
    return parts[::-1]
