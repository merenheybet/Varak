"""Divides a page into blocks, such as headings, text, tables and figures.

PP-DocLayoutV4 also tells the order in which the blocks are read.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image

from ocrllm.ocr.layout import reading_order
from ocrllm.ocr.models import BLOCKS

_SIDE = 800
_LEAST = 0.5
# The model's classes, in its own order, and what they are here. None leaves a block out,
# because it only repeats a part of another one.
_KINDS = (
    ("abstract", "text"),
    ("algorithm", "text"),
    ("aside_text", "aside"),
    ("chart", "figure"),
    ("content", "text"),
    ("display_formula", "text"),
    ("doc_title", "title"),
    ("figure_title", "caption"),
    ("footer", "footer"),
    ("footer_image", "footer"),
    ("footnote", "footnote"),
    ("formula_number", None),
    ("header", "header"),
    ("header_image", "header"),
    ("image", "figure"),
    ("inline_formula", None),
    ("number", "number"),
    ("paragraph_title", "heading"),
    ("reference", None),
    ("reference_content", "text"),
    ("seal", "figure"),
    ("table", "table"),
    ("text", "text"),
    ("vertical_text", "text"),
    ("vision_footnote", "caption"),
)


@dataclass(frozen=True)
class Block:
    kind: str
    # Left, top, right and bottom as fractions of the page.
    box: tuple[float, float, float, float]


class BlockFinder:
    def __init__(self, model: Path):
        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3
        self._model = onnxruntime.InferenceSession(
            str(model), options, providers=["CPUExecutionProvider"]
        )

    def find(self, image: Image.Image) -> list[Block]:
        """The blocks of the page, in reading order."""
        small = image.convert("RGB").resize((_SIDE, _SIDE), Image.Resampling.BICUBIC)
        pixels = np.asarray(small, np.float32).transpose(2, 0, 1)[None] / 255
        rows, _, places, before, _, _ = self._model.run(
            None,
            {
                "image": pixels,
                "im_shape": np.array([[_SIDE, _SIDE]], np.float32),
                "scale_factor": np.ones((1, 2), np.float32),
            },
        )
        sure = [i for i, row in enumerate(rows) if row[1] > _LEAST]
        # before[i, j] is positive if i is read before j. Most wins come first.
        chosen = places[0][sure]
        wins = (before[0][np.ix_(chosen, chosen)] > 0).sum(axis=1)
        result = []
        for index in np.argsort(-wins, kind="stable"):
            row = rows[sure[index]]
            kind = _KINDS[int(row[0])][1]
            xs, ys = row[2::2] / _SIDE, row[3::2] / _SIDE
            box = (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))
            if kind:
                result.append(Block(kind, box))
        return _without_inner(result)


def _box(polygon: list) -> tuple[float, float, float, float]:
    xs, ys = zip(*polygon, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _area(box: tuple) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _shared(a: tuple, b: tuple) -> float:
    left, top = max(a[0], b[0]), max(a[1], b[1])
    return _area((left, top, min(a[2], b[2]), min(a[3], b[3])))


def _without_inner(blocks: list[Block]) -> list[Block]:
    """Leaves out text blocks inside of a larger text block or table.

    Columns of one text would otherwise be read as if they stood apart.
    """
    return [
        block
        for block in blocks
        if block.kind != "text"
        or not any(
            other is not block
            and other.kind in ("text", "table")
            and _area(other.box) > _area(block.box)
            and _shared(block.box, other.box) > 0.8 * _area(block.box)
            for other in blocks
        )
    ]


def sort_into(
    blocks: list[Block], lines: list, aspect: float, script: str
) -> list[tuple[str, list]]:
    """Groups lines by their block: (kind, lines), all in reading order.

    Lines outside all blocks form groups of kind "text" of their own.
    """
    groups: dict[tuple[float, str], list] = {}
    latest = -1.0
    # Without blocks, this would be the order. It tells where stray lines belong.
    for line in reading_order(lines, aspect, script):
        box = _box(line.polygon)
        fitting = [
            i
            for i, block in enumerate(blocks)
            if _shared(box, block.box) > 0.5 * _area(box)
        ]
        if fitting:
            # The smallest one, as figures can contain captions.
            best = min(fitting, key=lambda i: _area(blocks[i].box))
            place, kind = float(best), blocks[best].kind
            latest = place
        else:
            place, kind = latest + 0.5, "text"
        groups.setdefault((place, kind), []).append(line)
    return [
        (kind, reading_order(own, aspect, script))
        for (_, kind), own in sorted(groups.items(), key=lambda item: item[0][0])
    ]


_finder: BlockFinder | None = None
_latest: tuple[Image.Image, list[Block]] | None = None


def blocks_of(image: Image.Image) -> list[Block]:
    """The blocks of this page. The latest page is remembered."""
    global _finder, _latest
    if _latest is None or _latest[0] is not image:
        _finder = _finder or BlockFinder(BLOCKS.fetch()[0])
        _latest = image, _finder.find(image)
    return _latest[1]


def in_order(image: Image.Image, lines: list, script: str) -> list:
    """The lines in reading order, block by block."""
    if len(lines) < 2:
        return list(lines)
    groups = sort_into(blocks_of(image), lines, image.width / image.height, script)
    return [line for _, own in groups for line in own]
