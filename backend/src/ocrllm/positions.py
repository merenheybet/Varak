"""Finds words on the scan by counting letters along each line.

This is an estimate. Only the line's position is known from OCR.
"""

import re
import unicodedata

from rapidfuzz.distance import Levenshtein

WORD = re.compile(r"\S+")
_NARROW = set("iıíìîïjltfr1I|!.,:;'’`´·•()[]{}-ادذرزوأإآ،؛")
_WIDE = set("mwMW@%—…سشصضطظ")


def _width(char: str) -> float:
    if unicodedata.combining(char):
        return 0.0
    if char.isspace():
        return 0.6
    if unicodedata.east_asian_width(char) in "WF":
        return 2.0
    if char in _NARROW:
        return 0.55
    if char in _WIDE:
        return 1.55
    return 1.25 if char.isupper() else 1.0


def pieces(text: str, script: str) -> list[tuple[int, int]]:
    """Start and end of each word, or of each character in Japanese."""
    if script == "japanese":
        return [(i, i + 1) for i, c in enumerate(text) if not c.isspace()]
    return [match.span() for match in WORD.finditer(text)]


def _to_original(offset: int, blocks: list) -> int:
    """Maps a place in the edited text to the same place in the original text."""
    for tag, old_start, old_end, new_start, new_end in blocks:
        if new_start <= offset <= new_end:
            if tag == "equal":
                return old_start + offset - new_start
            share = (offset - new_start) / max(new_end - new_start, 1)
            return round(old_start + share * (old_end - old_start))
    return blocks[-1][2] if blocks else 0


def word_boxes(
    text: str, original: str, polygon: list[list[float]], script: str, vertical: bool
) -> list[dict]:
    """Each word of text with its corners on the page, following the original."""
    widths = [_width(c) for c in original]
    places = [0.0]
    for width in widths:
        places.append(places[-1] + width)
    total = places[-1] or 1.0
    blocks = [
        (o.tag, o.src_start, o.src_end, o.dest_start, o.dest_end)
        for o in Levenshtein.opcodes(original, text)
    ]
    top_left, top_right, bottom_right, bottom_left = polygon

    def between(a, b, share):
        return [a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share]

    result = []
    for start, end in pieces(text, script):
        first = places[_to_original(start, blocks)] / total if blocks else 0.0
        last = places[_to_original(end, blocks)] / total if blocks else 1.0
        if script == "arabic":
            first, last = 1 - last, 1 - first
        if vertical:
            box = [
                between(top_left, bottom_left, first),
                between(top_right, bottom_right, first),
                between(top_right, bottom_right, last),
                between(top_left, bottom_left, last),
            ]
        else:
            box = [
                between(top_left, top_right, first),
                between(top_left, top_right, last),
                between(bottom_left, bottom_right, last),
                between(bottom_left, bottom_right, first),
            ]
        result.append({"start": start, "end": end, "polygon": box})
    return result
