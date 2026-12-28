"""Works out which words may have been misread.

The weights were fitted on the 32 reference pages of the test set. Fitted on one half of
them and tried on the other, level 3 marks 7 % of the words and finds 36 % of the wrong
ones. See docs/results/doubt-marks.md.
"""

import math

from rapidfuzz.distance import Levenshtein

from ocrllm.ocr.text import normalize
from ocrllm.ocr.scripts import line_script
from ocrllm.positions import pieces

# From these risks on, a word belongs to level 1, 2 or 3.
_LEVELS = (0.1, 0.2, 0.4)


def level(risk: float) -> int:
    return sum(risk >= limit for limit in _LEVELS)


def _chance(value: float) -> float:
    return 1 / (1 + math.exp(-value))


def _unsure(certainty: float) -> float:
    certain = min(max(certainty, 0.02), 0.9999)
    return math.log((1 - certain) / certain)


def risk_alone(certainty: float) -> float:
    """The risk if only PP-OCR has read the word."""
    return _chance(-0.42 + 0.41 * _unsure(certainty))


def risk_of_two(certainty: float, differs: bool, usual: float) -> float:
    """The risk of a word from a vision model that PP-OCR has read as well.

    usual is the share of words on the page that the two read differently. Where that
    is high, PP-OCR reads the page badly, and its objections mean little.
    """
    value = -1.84 + 0.44 * _unsure(certainty) + 2.24 * usual
    if differs:
        value += 2.88 - 4.1 * usual
    return _chance(value)


def plain_words(text: str, script: str) -> list[str]:
    """Each word without the differences that do not count as mistakes."""
    return [normalize(text[a:b], script) for a, b in pieces(text, script)]


def disagreements(text: str, other: str, script: str) -> list[float]:
    """For each word of text, the share of its letters that other reads differently."""
    words = plain_words(text, script)
    gap = "" if script == "japanese" else " "
    joined = gap.join(words)
    changed = [0] * (len(joined) + 1)
    for step in Levenshtein.editops(joined, normalize(other, script)):
        # A letter that only the other one has counts for the letter before it.
        place = step.src_pos - (step.tag == "insert")
        changed[min(max(place, 0), len(joined))] = 1
    result, start = [], 0
    for word in words:
        end = start + len(word)
        result.append(sum(changed[start:end]) / len(word) if word else 0.0)
        start = end + len(gap)
    return result


def _core(word: str) -> str:
    """The word without punctuation around it."""
    return word.strip(".,;:!?\"'()[]„“”‚‘’»«-=¬")


def differing(lines: list, script: str) -> list[list[bool] | None]:
    """For each word of each line, whether the second reader read it differently."""
    others = [plain_words(line.other or "", script) for line in lines]
    # A vision model often joins a word that the page splits at the end of a line.
    joined = set()
    for first, second in zip(others, others[1:]):
        if first and second and first[-1][-1:] in ("-", "=", "¬"):
            joined.add(_core(first[-1]) + _core(second[0]))
    result: list[list[bool] | None] = []
    for line, other in zip(lines, others, strict=True):
        if line.other is None:
            result.append(None)
            continue
        own = line_script(line.text, script)
        shares = disagreements(line.text, line.other, own)
        same = set() if own == "japanese" else {*other, *joined}
        words = plain_words(line.text, own)
        result.append(
            [
                share > 0 and word not in same and _core(word) not in joined
                for word, share in zip(words, shares, strict=True)
            ]
        )
    return result


def certainties(text: str, likely: list[float], script: str) -> list[float]:
    """For each word, how sure the model was of its least certain letter.

    likely has one value for each letter of text, not counting spaces.
    """
    before = 0
    places = []
    for char in text:
        places.append(before)
        before += not char.isspace()
    places.append(before)
    return [
        min(likely[places[a] : places[b]], default=1.0) for a, b in pieces(text, script)
    ]


def page_risks(lines: list, script: str) -> list[list[float] | None]:
    """The risk of each word of each line. None if nothing is known about a line."""
    facts, compared, different = [], 0, 0
    for line, differs in zip(lines, differing(lines, script), strict=True):
        own = line_script(line.text, script)
        if line.certain is None:
            facts.append(None)
            continue
        sure = certainties(line.text, list(line.certain), own)
        if differs is not None:
            compared += len(differs)
            different += sum(differs)
        facts.append((sure, differs))
    usual = different / compared if compared else 0.0
    result: list[list[float] | None] = []
    for fact in facts:
        if fact is None:
            result.append(None)
            continue
        sure, differs = fact
        if compared:
            differs = differs or [False] * len(sure)
            risks = [
                risk_of_two(c, d, usual) for c, d in zip(sure, differs, strict=True)
            ]
        else:
            risks = [risk_alone(c) for c in sure]
        result.append([round(x, 3) for x in risks])
    return result


def origins(text: str, original: str, script: str) -> list[int | None]:
    """For each word of the corrected text, its place in the original if unchanged."""
    now = [text[a:b] for a, b in pieces(text, script)]
    before = [original[a:b] for a, b in pieces(original, script)]
    result: list[int | None] = [None] * len(now)
    for block in Levenshtein.opcodes(before, now):
        if block.tag == "equal":
            for offset in range(block.dest_end - block.dest_start):
                result[block.dest_start + offset] = block.src_start + offset
    return result


def current_risks(
    text: str, original: str, risks: list[float] | None, script: str
) -> list[float]:
    """The risk of each word now. Words the user has changed carry none."""
    places = origins(text, original, script)
    if not risks or len(risks) != len(pieces(original, script)):
        return [0.0] * len(places)
    return [0.0 if place is None else risks[place] for place in places]
