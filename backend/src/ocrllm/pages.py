"""Puts together everything about a page, and whole documents as files."""

from functools import partial
from itertools import groupby
from pathlib import Path

from pypdf.errors import PyPdfError

from ocrllm import export
from ocrllm.doubt import current_risks, level
from ocrllm.languages import LANGUAGES
from ocrllm.ocr.scripts import line_script, main_script
from ocrllm.paragraphs import joins_next, keeps_hyphen
from ocrllm.positions import pieces, word_boxes
from ocrllm.searchable import searchable
from ocrllm.sections import sections

_WRITERS = {"docx": export.word, "md": export.markdown, "txt": export.plain}


class CannotExport(ValueError):
    """Why there is no file, in plain words."""


def page_script(language: str, lines: list[dict]) -> str:
    script = LANGUAGES[language]
    if script == "mixed":
        return main_script([line["original"] for line in lines])
    return script


def risks(line: dict, script: str) -> list[float]:
    """How doubtful each word of the line is now, after all corrections."""
    own = line_script(line["original"], script)
    return current_risks(line["text"], line["original"], line["doubts"], own)


def _full_page(page: dict, lines: list[dict], script: str, occurs) -> dict:
    result = []
    for index, line in enumerate(lines):
        after = (x["text"] for x in lines[index + 1 :] if x["role"] == "text")
        following = next(after, "")
        vertical = line["direction"] == "vertical"
        words = word_boxes(
            line["text"],
            line["original"],
            line["polygon"],
            line_script(line["original"], script),
            vertical,
            line["marks"],
        )
        if line["role"] == "text":
            for word, risk in zip(words, risks(line, script), strict=True):
                word["doubt"] = level(risk)
        joins = joins_next(line["text"], following)
        keeps = joins and keeps_hyphen(line["text"], following, occurs)
        result.append(
            line | {"words": words, "joins_next": joins, "keeps_hyphen": keeps}
        )
    return page | {"lines": result, "sections": sections(result, page["aspect"])}


def full_page(store, document: str, number: int) -> dict:
    """One page with its lines, words, highlights and sections."""
    page = store.page(document, number)
    lines = store.lines(page["id"])
    marked: dict[int, list] = {}
    for item in store.page_highlights(page["id"]):
        marked.setdefault(item["line_id"], []).append(item)
    lines = [line | {"highlights": marked.get(line["id"], [])} for line in lines]
    script = page_script(store.document(document)["language"], lines)
    return _full_page(page, lines, script, partial(store.occurs, document))


def doubtful_words(store, document: str, least: int) -> list[dict]:
    """The words that may have been misread, in reading order, with their lines."""
    language = store.document(document)["language"]
    found = []
    for number, page in groupby(store.document_lines(document), key=lambda x: x["page"]):
        lines = list(page)
        script = page_script(language, lines)
        for line in lines:
            read = line["doubts"]
            if line["role"] != "text" or not read or level(max(read)) < least:
                continue
            words = pieces(line["text"], line_script(line["original"], script))
            for index, risk in enumerate(risks(line, script)):
                if level(risk) >= least:
                    found.append(
                        {
                            "page": number,
                            "line": line["id"],
                            "word": index,
                            "text": line["text"][slice(*words[index])],
                            "context": line["text"],
                        }
                    )
    return found


def write_document(
    store,
    document: str,
    file: Path,
    chosen: list[dict],
    format: str,
    breaks: bool = True,
    by_line: bool = False,
    edges: bool = False,
    marks: bool = True,
    doubts: int = 0,
) -> bytes:
    """The text of the chosen pages as a file.

    doubts marks words that may be wrong: 0 none, 1 few, 2 more, 3 many.
    """

    def full(number: int) -> dict:
        return export.marked_up(full_page(store, document, number), marks, doubts)

    if format == "pdf":
        try:
            return searchable(file, chosen, lambda number: full(number)["lines"])
        except (PyPdfError, ValueError, KeyError, TypeError) as problem:
            raise CannotExport(
                "This PDF cannot be changed. Please export the text instead"
            ) from problem
    sheets = [
        export.sheet(full(page["number"]), by_line, edges)
        for page in chosen
        if page["status"] == "done"
    ]
    if not any(sheet.passages for sheet in sheets):
        raise CannotExport("None of these pages has been read yet")
    content = _WRITERS[format](sheets, breaks, by_line)
    return content.encode() if isinstance(content, str) else content
