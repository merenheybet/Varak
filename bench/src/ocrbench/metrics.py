"""Text normalisation and error measures. Scoring rules live only here."""

import re
import unicodedata
from collections import Counter
from functools import lru_cache

from rapidfuzz.distance import Levenshtein

# Zero-width characters, direction marks and the Arabic stretch character.
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u0640]")
# Arabic short vowels and related marks.
_HARAKAT = re.compile("[\u064b-\u0652\u0670]")
# Differences between printed books and digital editions that are not OCR errors:
# undotted final ya, and Arabic or Western digits.
_ARABIC_FORMS = str.maketrans("ى٠١٢٣٤٥٦٧٨٩", "ي0123456789")


def normalize(text: str, script: str) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFC", text))
    if script == "arabic":
        text = _HARAKAT.sub("", text).translate(_ARABIC_FORMS)
        # Digital editions add their own punctuation, so compare letters and digits.
        text = "".join(c if c.isalnum() else " " for c in text)
    joiner = "" if script == "japanese" else " "
    return joiner.join(text.split())


def cer(hypothesis: str, truth: str) -> float:
    """Character error rate. Both inputs must already be normalised."""
    if not truth:
        raise ValueError("truth is empty")
    return Levenshtein.distance(hypothesis, truth) / len(truth)


def bag_error(hypothesis: str, truth: str) -> float:
    """Like cer, but ignores order. Much lower than cer means wrong reading order."""
    if not truth:
        raise ValueError("truth is empty")
    h, t = Counter(hypothesis), Counter(truth)
    return max((t - h).total(), (h - t).total()) / len(truth)


@lru_cache(maxsize=4096)
def substring_distance(needle: str, haystack: str) -> int:
    """Fewest edits that turn needle into some substring of haystack."""
    previous = [0] * (len(haystack) + 1)
    for i, a in enumerate(needle, 1):
        current = [i]
        for j, b in enumerate(haystack, 1):
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a != b))
            )
        previous = current
    return min(previous)
