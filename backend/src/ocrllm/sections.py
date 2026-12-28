"""Builds the sections of a page: paragraphs and tables, with what they are."""

from itertools import groupby

from ocrllm.paragraphs import group
from ocrllm.tables import Cell, arrange, heads


def _table(lines: list[dict], aspect: float) -> dict | None:
    known = {line["id"]: line for line in lines}

    def parts(cell: Cell) -> list[dict]:
        own = sorted([cell, *cell.more], key=lambda c: (c.box[0], c.box[1]))
        return [{"line": x.line, "start": x.start, "end": x.end} for x in own]

    def text(cell: Cell) -> str:
        return " ".join(
            known[x["line"]]["text"][x["start"] : x["end"]] for x in parts(cell)
        )

    rows = arrange(lines, aspect)
    if not rows or max(len(row) for row in rows) < 2:
        return None
    return {
        "columns": max(cell.column + cell.span for row in rows for cell in row),
        "heads": heads(rows, text),
        "rows": [
            [
                {"column": cell.column, "span": cell.span, "parts": parts(cell)}
                for cell in row
            ]
            for row in rows
        ],
    }


def sections(lines: list[dict], aspect: float) -> list[dict]:
    """lines are those of one page, in order, with the places of their words."""
    text = [line for line in lines if line["role"] == "text"]
    result = []
    for block, own in groupby(text, key=lambda line: line["block"]):
        members = list(own)
        # Pages that were read before version 0.10 have no blocks.
        kind = members[0]["kind"] or "text"
        table = _table(members, aspect) if kind == "table" else None
        if table:
            paragraphs = []
        elif kind in ("title", "heading"):
            paragraphs = [[line["id"] for line in members]]
        else:
            paragraphs = group(members)
        result.append(
            {"block": block, "kind": kind, "paragraphs": paragraphs, "table": table}
        )
    return result
