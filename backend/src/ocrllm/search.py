"""Finds words in lines. Our code does this, never the language model."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    # False for matches that need a closer look: inside a longer word, or in
    # different capitals.
    exact: bool


def find(text: str, query: str) -> list[Match]:
    if not query.strip():
        return []
    result = []
    for found in re.finditer(re.escape(query), text, re.IGNORECASE):
        before = text[found.start() - 1 : found.start()] if found.start() else ""
        after = text[found.end() : found.end() + 1]
        whole = not (
            (re.match(r"\w", before) and re.match(r"\w", query[0]))
            or (re.match(r"\w", after) and re.match(r"\w", query[-1]))
        )
        result.append(
            Match(found.start(), found.end(), whole and found.group() == query)
        )
    return result
