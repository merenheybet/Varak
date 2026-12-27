"""Gives accurate page text the line positions found by another engine."""

import math
import statistics

from rapidfuzz.distance import Levenshtein

from ocrllm.ocr.text import normalize

# How much a line's length may differ from what its size on the page suggests.
_LENGTH_WEIGHT = 0.1
# Reward for ending a line where the page text has a line break.
_BREAK_BONUS = 2.0
# Cost of text that no line was found for: a fixed part and a part per letter. Cheaper
# than forcing it into a line that says something else.
_LOOSE_START = 5.0
_LOOSE_LETTER = 0.35
# How strictly such text must fit the size of the free ink.
_LOOSE_FIT = 0.4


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


def align(
    lines: list, text: str, script: str, aspect: float, free: dict | None = None
) -> tuple[list[str], list[tuple[int, str]]]:
    """Splits text into one part per line, in reading order. Keeps every word.

    lines need a polygon and a rough text. A part is empty if no text fits.
    The second result is text that no line was found for: (place, text), where place
    is the number of lines before it. That is only possible at the places in free,
    which maps them to the box of ink that no line covers.
    """
    units = _units(text, script)
    if not units:
        return [""] * len(lines), []
    if not lines:
        return [], [(0, text.strip())]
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
    heights = [_length(x.polygon, aspect, not vertical) for x in lines]
    usual = statistics.median(heights) or 1.0
    # Large letters need more room, but decorated ones are also packed more tightly.
    room = {
        place: _length(box, aspect, vertical)
        * min(1.0, usual / (_length(box, aspect, not vertical) or usual)) ** 0.5
        for place, box in (free or {}).items()
    }
    per_size = start[-1] / (sum(sizes) + sum(room.values()))
    rough = [normalize(x.text, script) for x in lines]

    # best[k]: lowest cost with the lines so far covering the first k units.
    best = [0.0] + [math.inf] * count
    choices = []
    skips = []

    def skip(costs: list[float]) -> list[float]:
        """Allows text between two lines that belongs to neither of them."""
        result, origin = list(costs), list(range(count + 1))
        if len(skips) in room:
            expected = room[len(skips)] * per_size
            for begin in range(count + 1):
                if costs[begin] == math.inf:
                    continue
                for end in range(begin + 1, count + 1):
                    length = start[end] - start[begin]
                    if length > 3 * expected + 12:
                        break
                    value = costs[begin] + _LOOSE_START + _LOOSE_LETTER * length
                    value += _LOOSE_FIT * abs(length - expected)
                    if units[end - 1][1]:
                        value -= _BREAK_BONUS
                    if value < result[end]:
                        result[end], origin[end] = value, begin
        skips.append(origin)
        return result

    best = skip(best)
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
        choices.append(choice)
        best = skip(following)
    if best[count] == math.inf:
        raise ValueError("the text is far too long for these lines")

    def words(begin: int, end: int) -> str:
        return joiner.join(piece for piece, _ in units[begin:end])

    parts: list[str] = []
    loose: list[tuple[int, str]] = []
    end = count
    for index in range(len(lines), -1, -1):
        begin = skips[index][end]
        if begin < end:
            loose.append((index, words(begin, end)))
        end = begin
        if index:
            begin = choices[index - 1][end]
            parts.append(words(begin, end))
            end = begin
    return parts[::-1], loose[::-1]
