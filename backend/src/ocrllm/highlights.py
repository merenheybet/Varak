"""Keeps highlights on their words while the text around them changes."""

from rapidfuzz.distance import Levenshtein

from ocrllm.positions import pieces


def moved(before: str, after: str, start: int, end: int, quote: str) -> tuple[int, int]:
    """Where the text from start to end is, once before has become after.

    An empty range means that the text is gone. quote is what was marked at first, which
    brings the highlight back if the text returns.
    """
    if before == after and start < end:
        return start, end
    if start >= end:
        place = after.find(quote)
        return (place, place + len(quote)) if place >= 0 else (0, 0)
    first, last = None, None
    for step in Levenshtein.opcodes(before, after):
        low, high = max(start, step.src_start), min(end, step.src_end)
        if step.tag == "equal" and low < high:
            begin = step.dest_start + low - step.src_start
            stop = begin + high - low
        elif step.tag == "replace" and low < high:
            # Letters that were exchanged belong to the highlight as a whole.
            begin, stop = step.dest_start, step.dest_end
        elif step.tag == "insert" and start < step.src_start < end:
            begin, stop = step.dest_start, step.dest_end
        else:
            continue
        first = begin if first is None else min(first, begin)
        last = stop if last is None else max(last, stop)
    if first is None or last is None or not after[first:last].strip():
        return 0, 0
    # Not the spaces around it.
    text = after[first:last]
    return first + len(text) - len(text.lstrip()), last - len(text) + len(text.rstrip())


def ranges(text: str, colours: list[str | None], script: str) -> list[tuple[int, int, str]]:
    """Joins neighbouring words that are marked in the same colour."""
    result: list[tuple[int, int, str]] = []
    latest = None
    for (start, end), colour in zip(pieces(text, script), colours, strict=True):
        if colour and colour == latest:
            result[-1] = (result[-1][0], end, colour)
        elif colour:
            result.append((start, end, colour))
        latest = colour
    return result
