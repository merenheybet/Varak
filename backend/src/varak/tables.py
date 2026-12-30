"""Works out rows and columns of a table from where its words stand."""

import re
import statistics
from dataclasses import dataclass, field


@dataclass
class Cell:
    """A piece of one line, with its place in the table."""

    line: int
    start: int
    end: int
    # Left, top, right and bottom as fractions of the page.
    box: tuple[float, float, float, float]
    row: int = 0
    column: int = 0
    span: int = 1
    # Pieces of other lines that belong to the same cell, such as a second row of words.
    more: list["Cell"] = field(default_factory=list)


# Dots that lead the eye from a label to its number.
_LEADER = re.compile(r"[.·•…\s_]*")


_SLOPES = [step / 500 for step in range(-10, 11)]
_LEANS = [step / 250 for step in range(-10, 11)]


def _box(polygon: list) -> tuple[float, float, float, float]:
    xs, ys = zip(*polygon, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def pieces(lines: list[dict], aspect: float) -> list[Cell]:
    """Splits lines where the space between two words is wide.

    aspect is the page's width divided by its height.
    """
    heights = [b[3] - b[1] for b in (_box(line["polygon"]) for line in lines)]
    usual = statistics.median(heights) / aspect
    result = []
    for line in lines:
        words = [
            (word, _box(word["polygon"]))
            for word in line["words"]
            if not _LEADER.fullmatch(line["text"][word["start"] : word["end"]])
        ]
        current: Cell | None = None
        for word, box in sorted(words, key=lambda item: item[1][0]):
            if current and box[0] - current.box[2] < 0.9 * usual:
                current.start = min(current.start, word["start"])
                current.end = max(current.end, word["end"])
                current.box = (
                    current.box[0],
                    min(current.box[1], box[1]),
                    max(current.box[2], box[2]),
                    max(current.box[3], box[3]),
                )
                continue
            current = Cell(line["id"], word["start"], word["end"], box)
            result.append(current)
    return result


def _rows(cells: list[Cell], slope: float) -> list[list[Cell]]:
    """slope is how far the rows move down from the left of the page to its right."""
    rows: list[list[tuple[Cell, float, float]]] = []

    def level(cell: Cell) -> tuple[Cell, float, float]:
        down = slope * (cell.box[0] + cell.box[2]) / 2
        return cell, cell.box[1] - down, cell.box[3] - down

    for item in sorted(map(level, cells), key=lambda x: x[1] + x[2]):
        middle = (item[1] + item[2]) / 2
        if rows:
            # Against the whole row, as letters differ in height.
            top = statistics.median(x[1] for x in rows[-1])
            end = statistics.median(x[2] for x in rows[-1])
            if middle < top + 0.7 * (end - top):
                rows[-1].append(item)
                continue
        rows.append([item])
    return [[cell for cell, _, _ in row] for row in rows]


def _middle(cell: Cell) -> float:
    return (cell.box[1] + cell.box[3]) / 2


def _borders(rows: list[list[Cell]], lean: float) -> list[float]:
    """Places between columns: where hardly any cell stands in the way.

    lean is how far the columns move to the right from the top of the page to its end.
    """
    full = [row for row in rows if len(row) > 1]
    cells = [
        (cell.box[0] - lean * _middle(cell), cell.box[2] - lean * _middle(cell))
        for row in full
        for cell in row
    ]
    if not cells:
        return []
    allowed = 0.08 * len(full)
    edges = sorted({x for cell in cells for x in cell})
    borders, free_from = [], None
    for left, right in zip(edges, edges[1:]):
        middle = (left + right) / 2
        crossing = sum(start < middle < end for start, end in cells)
        if crossing <= allowed:
            free_from = left if free_from is None else free_from
            free_to = right
        elif free_from is not None:
            borders.append((free_from + free_to) / 2)
            free_from = None
    return borders


def _tight(rows: list[list[Cell]], borders: list[float], lean: float) -> list[float]:
    """Borders between columns so close that some cells reach across.

    They show in rows that have two cells side by side in what looks like one column.
    """
    meeting: dict[int, list[float]] = {}
    full = [row for row in rows if len(row) > 1]
    for row in full:
        ordered = sorted(row, key=lambda c: c.box[0])
        for first, second in zip(ordered, ordered[1:]):
            down = lean * (_middle(first) + _middle(second)) / 2
            x = (first.box[2] + second.box[0]) / 2 - down
            starts = (sum(b <= c.box[0] - down + 0.005 for b in borders) for c in (first, second))
            if len(set(starts)) == 1:
                meeting.setdefault(sum(b <= x for b in borders), []).append(x)
    return [statistics.median(x) for x in meeting.values() if len(x) > 0.3 * len(full)]


def _with_labels(rows: list[list[Cell]]) -> list[list[Cell]]:
    """Joins a label with its row, if the label alone stands a little too high or low."""
    result: list[list[Cell]] = []
    for row in rows:
        before = result[-1] if result else []
        for alone, other in ((row, before), (before, row)):
            if len(alone) != 1 or alone[0].column or alone[0].span > 1 or not other:
                continue
            taken = any(cell.column == 0 for cell in other)
            label = alone[0]
            middle = statistics.median(_middle(cell) for cell in other)
            if not taken and label.box[1] < middle < label.box[3]:
                result[-1] = sorted([label, *other], key=lambda c: c.column)
                break
        else:
            result.append(row)
    return result


_NUMBER = re.compile(r"[\d\s.,:;%()+$€£§*/'\-–—]+")


def heads(rows: list[list[Cell]], text_of) -> int:
    """How many rows at the top are headings: all before the first row of numbers."""
    for index, row in enumerate(rows):
        others = [text_of(cell) for cell in row if cell.column > 0]
        # Years can be headings too, so a row needs a label to count as numbers.
        numbers = sum(bool(_NUMBER.fullmatch(x)) for x in others)
        if len(row) > len(others) and others and numbers > len(others) / 2:
            return min(index, 6)
    return min(1, len(rows) - 1) if rows else 0


def arrange(lines: list[dict], aspect: float) -> list[list[Cell]]:
    """The cells of a table, row by row. Every cell knows its column and its width."""
    if not lines:
        return []
    cells = pieces(lines, aspect)
    # Scans of thick books slope and lean a little. Rows that fit need the fewest rows.
    slope = min(_SLOPES, key=lambda x: (len(_rows(cells, x)), abs(x)))
    rows = _rows(cells, slope)
    # The right lean shows the most columns.
    lean = max(_LEANS, key=lambda x: (len(_borders(rows, x)), -abs(x)))
    borders = _borders(rows, lean)
    borders = sorted([*borders, *_tight(rows, borders, lean)])
    result = []
    for index, row in enumerate(rows):
        filled: dict[int, Cell] = {}
        for cell in sorted(row, key=lambda c: c.box[0]):
            width = cell.box[2] - cell.box[0]
            left = cell.box[0] - lean * _middle(cell)
            # A cell belongs to every column that it fills noticeably.
            inner = [
                place
                for place, x in enumerate(borders)
                if left + 0.15 * width < x < left + 0.85 * width
            ]
            start = left + 0.15 * width
            cell.row = index
            cell.column = sum(x <= start for x in borders)
            cell.span = len(inner) + 1
            if cell.column in filled:
                filled[cell.column].more.append(cell)
            else:
                filled[cell.column] = cell
        result.append(list(filled.values()))
    result = _with_labels(result)
    # Leave out columns that nothing starts in.
    used = sorted({cell.column for row in result for cell in row})
    for row in result:
        for cell in row:
            end = cell.column + cell.span
            cell.span = sum(cell.column <= x < end for x in used)
            cell.column = used.index(cell.column)
    return result
