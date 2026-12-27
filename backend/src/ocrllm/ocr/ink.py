"""Finds words and lines from the ink on the page, without reading anything."""

import statistics

import numpy as np
from PIL import Image

from ocrllm.positions import pieces, widths

# Costs, in units of the line's height.
_WIDTH = 1.0  # a word is wider or narrower than its letters suggest
_CUT = 0.9  # a word border goes through ink
_GAP = 0.8  # reward for a border in a wide gap
_SKIP = 0.35  # ink before the first or after the last word, such as ornaments
_STEPS = 6  # possible borders inside ink, per line height


def ink_of(image: Image.Image) -> np.ndarray:
    """True where the page is clearly darker than the paper around it."""
    grey = np.asarray(image.convert("L"), dtype=np.float32)
    small = image.convert("L").resize(
        (max(1, image.width // 32), max(1, image.height // 32)), Image.Resampling.BOX
    )
    # The paper is not evenly bright on photos, so compare with the surroundings.
    paper = np.asarray(
        small.resize(image.size, Image.Resampling.BILINEAR), dtype=np.float32
    )
    return grey < paper - 40


def _runs(filled: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate(([0], filled.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


def _strip(ink: np.ndarray, polygon: list, vertical: bool) -> np.ndarray:
    """The part of the page inside a line, following its slope, as reading goes."""
    height, width = ink.shape
    (x1, y1), (x2, y2), (x3, y3), (x4, y4) = [(x * width, y * height) for x, y in polygon]
    along = max(2, round(((y4 - y1) if vertical else (x2 - x1))))
    across = max(2, round(((x2 - x1) if vertical else (y4 - y1))))
    a = np.linspace(0, 1, along)[None, :]
    b = np.linspace(0, 1, across)[:, None]
    if vertical:
        a, b = a, b
        x = (x1 + (x4 - x1) * a) * (1 - b) + (x2 + (x3 - x2) * a) * b
        y = (y1 + (y4 - y1) * a) * (1 - b) + (y2 + (y3 - y2) * a) * b
    else:
        x = (x1 + (x2 - x1) * a) * (1 - b) + (x4 + (x3 - x4) * a) * b
        y = (y1 + (y2 - y1) * a) * (1 - b) + (y4 + (y3 - y4) * a) * b
    rows = np.clip(np.rint(y).astype(int), 0, height - 1)
    columns = np.clip(np.rint(x).astype(int), 0, width - 1)
    return ink[rows, columns]


def word_marks(
    ink: np.ndarray, polygon: list, text: str, script: str, vertical: bool, scale: float
) -> list[list[float]] | None:
    """Where each word starts and ends along the line, from 0 to 1, as reading goes.

    Starts from the widths of the letters and moves the borders into the white gaps.
    scale is the usual width of one letter on this page, in line heights.
    """
    words = pieces(text, script)
    strip = _strip(ink, polygon, vertical)
    height, length = strip.shape
    if not words or length < 8:
        return None
    if script == "arabic":
        strip = strip[:, ::-1]
    # Thin horizontal lines and specks are not letters.
    filled = strip.sum(axis=0) > max(1, 0.04 * height)
    runs = _runs(filled)
    if not runs:
        return None
    letters = widths(text)
    space = widths(" ")[0]
    sizes = [sum(letters[a:b]) for a, b in words]
    total = sum(sizes) + space * (len(words) - 1)
    inked = runs[-1][1] - runs[0][0]

    # Places where a border may be: gaps, and steps inside ink where words touch.
    places: list[tuple[float, float, float]] = []  # end of word, start of next, cost
    step = max(2, round(height / _STEPS))
    for index, (left, right) in enumerate(runs):
        for at in range(left + step, right - step + 1, step):
            places.append((at, at, _CUT))
        if index + 1 < len(runs):
            following = runs[index + 1][0]
            gap = (following - right) / height
            places.append((right, following, -_GAP * min(gap / 0.35, 1.0)))
    places.sort()
    starts = [(float(a), _SKIP * (a - runs[0][0]) / height) for a, _ in runs]
    ends = [(float(b), _SKIP * (runs[-1][1] - b) / height) for _, b in runs]

    best = None
    # Lines are stretched to fill the column, so try this line's own width as well.
    for unit in {inked / total, min(scale * height, inked / total)}:
        found = _fit([size * unit for size in sizes], places, starts, ends, height)
        if found and (best is None or found[0] < best[0]):
            best = found
    if best is None:
        return None
    marks = [[a / length, b / length] for a, b in best[1]]
    return marks


def _fit(sizes, places, starts, ends, height):
    """Chooses borders so that word widths fit and borders lie in gaps."""
    here = [(cost, at, None) for at, cost in starts]
    ats = np.array([p[0] for p in places], dtype=np.float64)
    nexts = np.array([p[1] for p in places], dtype=np.float64)
    fixed = np.array([p[2] for p in places], dtype=np.float64)
    origin = np.array([h[1] for h in here], dtype=np.float64)
    costs = np.array([h[0] for h in here], dtype=np.float64)
    back = []

    def width_cost(ends_at, size):
        width = ends_at[None, :] - origin[:, None]
        # Small words may be off by more than their share.
        off = np.abs(width - size) / height * _WIDTH
        return np.where(width > 0.15 * height, off, np.inf)

    for size in sizes[:-1]:
        if not len(places):
            return None
        table = costs[:, None] + width_cost(ats, size)
        chosen = table.argmin(axis=0)
        costs = table[chosen, np.arange(len(places))] + fixed
        back.append((chosen, ats))
        origin = nexts
    last = np.array([at for at, _ in ends], dtype=np.float64)
    extra = np.array([cost for _, cost in ends], dtype=np.float64)
    table = costs[:, None] + width_cost(last, sizes[-1]) + extra[None, :]
    place, end = np.unravel_index(table.argmin(), table.shape)
    if not np.isfinite(table[place, end]):
        return None
    marks = []
    until = float(last[end])
    for chosen, stops in reversed(back):
        marks.append((float(nexts[place]), until))
        until = float(stops[place])
        place = chosen[place]
    marks.append((starts[place][0], until))
    return float(table.min()), marks[::-1]


def letter_scale(lines: list, aspect: float) -> float:
    """The usual width of one letter in line heights, over all lines of a page."""
    found = []
    for line in lines:
        xs = [x * aspect for x, _ in line.polygon]
        ys = [y for _, y in line.polygon]
        long, short = max(xs) - min(xs), max(ys) - min(ys)
        if long < short:
            long, short = short, long
        letters = sum(widths(line.text))
        if letters > 12 and short > 0:
            found.append(long / short / letters)
    return statistics.median(found) if found else 0.35


def ink_box(ink: np.ndarray, top: float, bottom: float, left: float, right: float):
    """The box around the ink in a part of the page, or None if it is empty."""
    height, width = ink.shape
    rows = slice(max(0, round(top * height)), round(bottom * height))
    columns = slice(max(0, round(left * width)), round(right * width))
    part = ink[rows, columns]
    if part.size == 0:
        return None
    across = _merge(_runs(part.mean(axis=1) > 0.004), 0.012 * height)
    if not across:
        return None
    # The tallest stretch of ink, not a page number or a speck near it.
    a, b = max(across, key=lambda r: part[r[0] : r[1]].sum())
    # Specks at the sides are not part of it.
    shares = np.cumsum(part[a:b].sum(axis=0))
    left_end = int(np.searchsorted(shares, 0.004 * shares[-1]))
    right_end = int(np.searchsorted(shares, 0.996 * shares[-1]))
    if b - a < 0.006 * height or right_end - left_end < 0.02 * width:
        return None
    x1, x2 = columns.start + left_end, columns.start + right_end + 1
    y1, y2 = rows.start + a, rows.start + b
    return [
        [x1 / width, y1 / height],
        [x2 / width, y1 / height],
        [x2 / width, y2 / height],
        [x1 / width, y2 / height],
    ]


def _merge(runs: list[tuple[int, int]], gap: float) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for start, end in runs:
        if result and start - result[-1][1] <= gap:
            result[-1] = (result[-1][0], end)
        else:
            result.append((start, end))
    return result
