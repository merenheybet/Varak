"""Scores tables: do cells keep their neighbours to the right and below?

The truth comes from PDFs with real text. It is a list of [text, [left, top, right,
bottom]] for each piece of text, with places as fractions of the page.
"""

import json
import re
from pathlib import Path


def _plain(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.lower())


def _with_digits(pairs: set) -> set:
    return {x for x in pairs if any(c.isdigit() for c in x[1] + x[2])}


def true_pairs(pieces: list, box: tuple) -> set:
    """Neighbours among the pieces of text inside the table."""
    left, top, right, bottom = box
    cells = [
        (_plain(text), b)
        for text, b in pieces
        if left - 0.01 < (b[0] + b[2]) / 2 < right + 0.01
        and top - 0.005 < (b[1] + b[3]) / 2 < bottom + 0.005
    ]
    cells = [cell for cell in cells if cell[0]]
    pairs = set()
    for text, b in cells:
        beside = [
            (o[0], name)
            for name, o in cells
            if o[0] >= b[2] - 0.003
            and min(o[3], b[3]) - max(o[1], b[1]) > 0.5 * min(o[3] - o[1], b[3] - b[1])
        ]
        below = [
            (o[1], name)
            for name, o in cells
            if o[1] >= (b[1] + b[3]) / 2 and min(o[2], b[2]) > max(o[0], b[0])
        ]
        if beside:
            pairs.add(("right", text, min(beside)[1]))
        if below:
            pairs.add(("below", text, min(below)[1]))
    return _with_digits(pairs)


def found_pairs(table: dict, lines: dict[int, dict]) -> set:
    """Neighbours according to the rows and columns that the app worked out."""
    rows = [
        sorted(
            (
                cell["column"],
                cell["span"],
                _plain(
                    " ".join(
                        lines[x["line"]]["text"][x["start"] : x["end"]]
                        for x in cell["parts"]
                    )
                ),
            )
            for cell in row
        )
        for row in table["rows"]
    ]
    pairs = set()
    for index, row in enumerate(rows):
        filled = [cell for cell in row if cell[2]]
        pairs |= {("right", a[2], b[2]) for a, b in zip(filled, filled[1:])}
        for column, span, text in filled:
            for lower in rows[index + 1 :]:
                under = [
                    name
                    for start, wide, name in lower
                    if name and start < column + span and column < start + wide
                ]
                if under:
                    pairs.add(("below", text, under[0]))
                    break
    return _with_digits(pairs)


def score(found: set, true: set) -> tuple[float, float]:
    """The share of found pairs that are right, and of true pairs that were found."""
    both = len(found & true)
    return both / max(1, len(found)), both / max(1, len(true))


def load(folder: Path) -> list[tuple[Path, list]]:
    return [
        (file, json.loads(file.with_suffix(".json").read_text("utf-8")))
        for file in sorted(folder.glob("*.png"))
        if file.with_suffix(".json").exists()
        # Scans without text of their own have an empty truth.
        and json.loads(file.with_suffix(".json").read_text("utf-8"))
    ]
