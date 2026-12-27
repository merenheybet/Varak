"""Finds words in lines. Our code does this, never the language model."""

import re
from collections.abc import Callable
from dataclasses import dataclass

from ocrllm.ocr.scripts import script_of
from ocrllm.paragraphs import joins_next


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


def _across(first: str, second: str, query: str) -> list[tuple[int, int, bool]]:
    """Matches that begin in the first line and end in the second.

    Returns the start in the first line, the end in the second, and if it is exact.
    """
    if joins_next(first, second):
        # The hyphen may only split the word, or belong to it.
        joined = [(first[:-1], ""), (first, "")]
    elif script_of(first[-1:]) == "japanese":
        joined = [(first, "")]
    else:
        joined = [(first, " ")]
    result: dict[tuple[int, int], bool] = {}
    for head, gap in joined:
        # Only the end of one line and the start of the next can matter.
        skip = max(0, len(head) - len(query) - 1)
        text = head[skip:] + gap + second[: len(query) + 1]
        border = len(head) - skip
        for match in find(text, query):
            if match.start < border and match.end > border + len(gap):
                place = (match.start + skip, match.end - border - len(gap))
                result[place] = result.get(place, False) or match.exact
    return [(start, end, exact) for (start, end), exact in result.items()]


def find_in(lines: list[dict], query: str) -> list[dict]:
    """Finds the query in lines that follow each other, also across a line end.

    A match that runs on has the part in the next line as its rest.
    """
    query = " ".join(query.split())
    if not query:
        return []
    result = []
    for index, line in enumerate(lines):
        place = {"line": line["id"], "page": line["page"], "text": line["text"]}
        for match in find(line["text"], query):
            result.append(
                place
                | {"start": match.start, "end": match.end, "exact": match.exact}
                | {"edited": line["edited"], "rest": None}
            )
        if index + 1 == len(lines) or not line["text"]:
            continue
        after = lines[index + 1]
        for start, end, exact in _across(line["text"], after["text"], query):
            rest = {"line": after["id"], "end": end, "text": after["text"]}
            edited = line["edited"] or after["edited"]
            result.append(
                place
                | {"start": start, "end": len(line["text"]), "exact": exact}
                | {"edited": edited, "rest": rest}
            )
    return result


def as_place(match: dict) -> dict:
    """The place of a match, with the text that is expected there."""
    rest = match.get("rest")
    return {
        "line": match["line"],
        "start": match["start"],
        "end": match["end"],
        "found": match["text"][match["start"] : match["end"]],
        "rest": rest
        and {
            "line": rest["line"],
            "end": rest["end"],
            "found": rest["text"][: rest["end"]],
        },
    }


class Conflict(ValueError):
    pass


def replacements(
    places: list[dict], new: str, text_of: Callable[[int], str]
) -> dict[int, tuple[str, str]]:
    """Works out the new text of each line, and refuses places that no longer fit."""
    by_line: dict[int, list[tuple[int, int, str, str]]] = {}
    for place in places:
        by_line.setdefault(place["line"], []).append(
            (place["start"], place["end"], place["found"], new)
        )
        if rest := place.get("rest"):
            # The new text goes where the match begins. Its rest is removed.
            by_line.setdefault(rest["line"], []).append(
                (0, rest["end"], rest["found"], "")
            )
    texts = {}
    for line, found in by_line.items():
        old = text = text_of(line)
        limit = len(old)
        for start, end, expected, put in sorted(found, reverse=True):
            if not 0 <= start < end <= limit:
                raise Conflict("two of these places overlap, or do not exist")
            if old[start:end] != expected:
                raise Conflict("the text has changed in the meantime")
            text = text[:start] + put + text[end:]
            limit = start
        texts[line] = (old, " ".join(text.split()))
    return texts
