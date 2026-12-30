"""Words that a hyphen splits between two lines of a scan.

The app often stores such a word whole, in one of the two lines. A single line that is
read again shows only its own part, which must not replace the whole word.
"""

from collections.abc import Callable

from rapidfuzz.distance import Levenshtein

HYPHENS = "-\u2010\u00ad\u2e17=\u00ac"


def _alike(first: str, second: str) -> float:
    return Levenshtein.normalized_similarity(first.casefold(), second.casefold())


def _is_end(part: str, word: str) -> bool:
    return len(part) < len(word) and _alike(part, word[-len(part) :]) >= 0.5


def _is_start(part: str, word: str) -> bool:
    return len(part) < len(word) and _alike(part, word[: len(part)]) >= 0.5


def _split(word: str) -> bool:
    """True if a line that ends with this word goes on in the next one."""
    return len(word) > 1 and word[-1] in HYPHENS and word[-2].isalpha()


def _join(head: str, tail: str, stored: str) -> str:
    """The whole word if head and tail are the two parts of stored, otherwise nothing.

    Old hyphens are often misread, such as "ober:" or "ges". Without a clear hyphen, the
    parts must therefore add up to the stored word almost exactly.
    """
    if not head or not tail:
        return ""
    if _split(head):
        options, enough = (head[:-1] + tail, head[:-1] + "-" + tail), 0.5
    else:
        options, enough = (head[:-1] + tail, head + tail), 0.9
    whole = max(options, key=lambda word: _alike(word, stored))
    return whole if _alike(whole, stored) >= enough else ""


def keep_whole(
    old: str,
    new: str,
    before: str,
    after: str,
    read_before: Callable[[], str],
    read_after: Callable[[], str],
) -> str:
    """Corrects a line that was read again for words split at its start or end.

    old is the stored text of the line and new what the scan shows. before and after
    are the stored texts of its neighbours. read_before and read_after read those on
    the scan, and are only called if a word may be split there.
    """
    had, words = old.split(), new.split()
    if not had or not words:
        return new
    above, below = before.split(), after.split()

    # If the line above is stored with its hyphen, both lines are as on the scan.
    if not (above and _split(above[-1])):
        part = words[0]
        whole_here = _is_end(part, had[0])
        whole_above = (
            above
            and _is_end(part, above[-1])
            and len(words) > 1
            and _alike(words[1], had[0]) > _alike(part, had[0])
        )
        if whole_here or whole_above:
            head = (read_before().split() or [""])[-1]
            if whole_above and _join(head, part, above[-1]):
                words = words[1:]
            elif whole_here:
                whole = _join(head, part, had[0])
                if _alike(whole, had[0]) > _alike(part, had[0]):
                    words[0] = whole

    if len(words[-1]) > 1 and not _split(had[-1]):
        head = words[-1]
        part = head[:-1]
        whole_here = _is_start(part, had[-1]) and head != had[-1]
        whole_below = (
            below
            and _is_start(part, below[0])
            and len(words) > 1
            and _alike(words[-2], had[-1]) > _alike(head, had[-1])
        )
        if whole_below and _split(head):
            words = words[:-1]
        elif whole_here or whole_below:
            tail = (read_after().split() or [""])[0]
            if whole_below and _join(head, tail, below[0]):
                words = words[:-1]
            elif whole_here:
                whole = _join(head, tail, had[-1])
                if _alike(whole, had[-1]) > _alike(head, had[-1]):
                    words[-1] = whole
    return " ".join(words)
