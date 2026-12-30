"""Tells which alphabet a text is written in."""

import re
from collections import Counter

_LETTERS = {
    "arabic": re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]"),
    "greek": re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]"),
    "japanese": re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff66-\uff9f]"),
    "latin": re.compile(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]"),
}
MIXED = "mixed"


def count(text: str) -> dict[str, int]:
    return {name: len(letters.findall(text)) for name, letters in _LETTERS.items()}


def script_of(text: str, fallback: str = "latin") -> str:
    """The alphabet of most letters. Text without letters gets the fallback."""
    counts = count(text)
    best = max(counts, key=counts.__getitem__)
    return best if counts[best] else fallback


def main_script(texts: list[str], fallback: str = "latin") -> str:
    """The alphabet that most of the text is written in."""
    total: Counter[str] = Counter()
    for text in texts:
        total.update(count(text))
    best = max(total, key=total.__getitem__, default=fallback)
    return best if total[best] else fallback


def line_script(text: str, page: str) -> str:
    """The alphabet that decides how a line runs, on a page mainly in another."""
    own = script_of(text, page)
    # Numbers and Latin words in Japanese follow the direction of the text around them.
    return page if page == "japanese" and own in ("latin", "greek") else own
