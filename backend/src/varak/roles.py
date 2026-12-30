"""Tells printed page numbers from the text of a page."""

import re
from collections import Counter

# One number, possibly with the usual decoration: - 5 -, [5], (٥), 5.
_NUMBER = re.compile(r"[\s\-–—·.•*\[(]*(\d{1,4})[\s\-–—·.•*\])]*")
_FEWEST_LINES = 4
# Space between a page number and a running title, in line heights. The number of a
# chapter stands closer to its title.
_TITLE_GAP = 2.5


def printed_number(text: str) -> int | None:
    """The number, if text is nothing but a page number. Reads digits of any script."""
    found = _NUMBER.fullmatch(text)
    return int(found[1]) if found else None


def _height(span: tuple[float, float]) -> float:
    return span[1] - span[0]


def _same_row(a: tuple[float, float], b: tuple[float, float]) -> bool:
    shared = min(a[1], b[1]) - max(a[0], b[0])
    return shared > 0.4 * min(_height(a), _height(b))


def _gap(a: dict, b: dict) -> float:
    (left, right), (start, end) = (
        (min(x for x, _ in line["polygon"]), max(x for x, _ in line["polygon"]))
        for line in (a, b)
    )
    return max(start - right, left - end)


def mark(lines: list[dict]) -> list[dict]:
    """Adds a role to every line of one page: "text" or "page_number".

    A page number stands at the very top or bottom of a page that has text: alone, or
    at the outer end of a running title.
    """
    spans = []
    for line in lines:
        ys = [y for _, y in line["polygon"]]
        spans.append((min(ys), max(ys)))
        line["role"] = "text"
    if len(lines) < _FEWEST_LINES:
        return lines
    for outer in (min, max):
        edge = outer(range(len(lines)), key=lambda i: sum(spans[i]))
        row = [i for i in range(len(lines)) if _same_row(spans[i], spans[edge])]
        numbers = [i for i in row if printed_number(lines[i]["original"]) is not None]
        if len(numbers) != 1 or len(row) > 2:
            continue
        index = numbers[0]
        if len(row) == 2:
            title = row[0] if row[1] == index else row[1]
            if _gap(lines[index], lines[title]) < _TITLE_GAP * _height(spans[index]):
                continue
        lines[index]["role"] = "page_number"
        # A page has one number. The top one is seen first.
        break
    return lines


def offset(numbers: dict[int, int]) -> int | None:
    """How far printed numbers are ahead of the pages of the file, if that is clear.

    numbers maps the page in the file to the number printed on it.
    """
    if len(numbers) < 3:
        return None
    found, count = Counter(n - page for page, n in numbers.items()).most_common(1)[0]
    return found if count >= 3 and count > 0.6 * len(numbers) else None


def stuck_number(lines: list[dict], expected: int) -> bool:
    """True if the page number was read as the first word of the first line."""
    if len(lines) < _FEWEST_LINES or any(x["role"] == "page_number" for x in lines):
        return False
    first = lines[0]
    words = first["text"].split()
    return (
        not first["edited"]
        and not lines[1]["edited"]
        and len(words) > 1
        and words[0].isdigit()
        and int(words[0]) == expected
        and min(y for _, y in first["polygon"]) < 0.2
    )
