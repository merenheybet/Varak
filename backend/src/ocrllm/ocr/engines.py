"""OCR engines. Each takes an image and returns lines."""

import statistics
from dataclasses import dataclass, replace

import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein
from PIL import Image
from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
from rapidocr.ch_ppocr_rec.typings import TextRecInput

from ocrllm.ocr.align import align
from ocrllm.ocr.blocks import in_order
from ocrllm.ocr.ink import ink_box, ink_of
from ocrllm.ocr.llama import LlamaServer
from ocrllm.ocr.scripts import MIXED, main_script
from ocrllm.ocr.text import normalize
from ocrllm.ocr.models import MODELS
from ocrllm.ocr.nemotron import NemotronEngine
from ocrllm.ocr.images import fit_megapixels


@dataclass(frozen=True)
class Line:
    text: str
    # Corner points as fractions of page width and height. None for whole-page models.
    polygon: list[list[float]] | None = None
    confidence: float | None = None
    # Block type, such as Title or Text, from engines that detect it.
    section: str | None = None
    # How sure the reader was of each letter, not counting spaces.
    certain: tuple[float, ...] | None = None
    # What a second reader read in the same place.
    other: str | None = None


@dataclass(frozen=True)
class Reading:
    text: str
    confidence: float
    certain: tuple[float, ...] | None = None


_V5 = {
    "latin": LangRec.LATIN,
    "greek": LangRec.EL,
    "arabic": LangRec.ARABIC,
    "japanese": LangRec.CH,
}
_V6 = {"latin": LangRec.EN, "japanese": LangRec.JAPAN}


class PaddleEngine:
    def __init__(self, version: int):
        self.languages = {5: _V5, 6: _V6}[version]
        self._version = version
        self._loaded: dict[str, RapidOCR] = {}

    def supports(self, script: str) -> bool:
        return script in self.languages

    def loaded(self, script: str) -> RapidOCR:
        if script not in self._loaded:
            v5 = self._version == 5
            self._loaded[script] = RapidOCR(
                params={
                    "Global.log_level": "error",
                    # Keep doubtful lines: we want to measure them, not hide them.
                    "Global.text_score": 0.0,
                    "Rec.lang_type": self.languages[script],
                    "Rec.ocr_version": OCRVersion.PPOCRV5 if v5 else OCRVersion.PPOCRV6,
                    "Rec.model_type": ModelType.MOBILE if v5 else ModelType.MEDIUM,
                }
            )
        return self._loaded[script]

    def find(
        self, image: Image.Image, script: str = "latin"
    ) -> tuple[list, list[np.ndarray]]:
        """The places of all lines, and a level picture of each."""
        engine = self.loaded(script)
        pixels = np.asarray(image)[:, :, ::-1]
        found = engine(pixels, use_det=True, use_cls=False, use_rec=False)
        if found.boxes is None:
            return [], []
        size = np.array([image.width, image.height])
        pieces = engine.crop_text_regions(pixels, found.boxes)
        return [(box / size).tolist() for box in found.boxes], pieces

    def recognise(self, pieces: list[np.ndarray], script: str) -> list[Reading]:
        if not pieces:
            return []
        model = self.loaded(script)._load_rec_model()
        result = model(TextRecInput(img=pieces, return_word_box=True))
        if result.txts is None:
            return [Reading("", 0.0)] * len(pieces)
        readings = []
        for text, score, words in zip(
            result.txts, result.scores, result.word_results, strict=True
        ):
            groups = getattr(words, "char_confs", None) or []
            certain = tuple(float(x) for group in groups for x in group)
            # Arabic comes in another order here, so its letters cannot be matched.
            fits = script != "arabic" and len(certain) == len("".join(text.split()))
            readings.append(Reading(text, float(score), certain if fits else None))
        return readings

    def read(self, image: Image.Image, script: str) -> list[Line]:
        # RapidOCR also has a check for single lines that are upside down (cls). It is
        # left out, because it turns many good lines, in Greek and old German print
        # above all. straight.py turns whole pages instead.
        polygons, pieces = self.find(image, script)
        lines = [
            Line(x.text, polygon, x.confidence, certain=x.certain)
            for polygon, x in zip(polygons, self.recognise(pieces, script), strict=True)
        ]
        return in_order(image, lines, script)

    def close(self) -> None:
        self._loaded.clear()


def crop(image: Image.Image, polygon: list[list[float]]) -> Image.Image:
    xs = [x * image.width for x, _ in polygon]
    ys = [y * image.height for _, y in polygon]
    pad = 0.15 * min(max(xs) - min(xs), max(ys) - min(ys))
    return image.crop(
        (
            round(max(0, min(xs) - pad)),
            round(max(0, min(ys) - pad)),
            round(min(image.width, max(xs) + pad)),
            round(min(image.height, max(ys) + pad)),
        )
    )


def lines_of(text: str, likely: list[float] | None = None) -> list[Line]:
    """The lines of a page's text. likely is how sure the model was of each character."""
    result, start = [], 0
    for row in text.splitlines(keepends=True):
        certain = None
        if likely is not None:
            own = likely[start : start + len(row)]
            certain = tuple(x for c, x in zip(row, own) if not c.isspace())
        start += len(row)
        if row.strip():
            result.append(Line(row.strip(), certain=certain))
    return result


class VisionEngine:
    """A vision model reading the whole page, or each line found by PP-OCR."""

    def __init__(self, model: str, by_line: bool):
        self._model = MODELS[model]
        self._arabic_only = model.startswith("nuqta")
        self._finder = PaddleEngine(5) if by_line else None
        self._server = LlamaServer(*self._model.fetch())

    def supports(self, script: str) -> bool:
        return script == "arabic" or not self._arabic_only

    def read(self, image: Image.Image, script: str) -> list[Line]:
        prompt = self._model.prompt
        if self._finder is None:
            page = fit_megapixels(image, self._model.page_megapixels)
            return lines_of(*self._server.ask_with_certainty(prompt, page))
        return [
            Line(
                " ".join(self._server.ask(prompt, crop(image, found.polygon)).split()),
                found.polygon,
            )
            for found in self._finder.read(image, script)
        ]

    def close(self) -> None:
        self._server.close()


def free_places(
    found: list[Line], ink: np.ndarray, script: str
) -> dict[int, list[list[float]]]:
    """Ink between two lines that belongs to neither: place -> box.

    Such as a decorated heading that PP-OCR did not take for text.
    """
    if script == "japanese" or not found:
        return {}
    spans = [
        (min(y for _, y in x.polygon), max(y for _, y in x.polygon)) for x in found
    ]
    usual = statistics.median(bottom - top for top, bottom in spans)
    result = {}
    for index in range(len(found) + 1):
        top = spans[index - 1][1] if index else 0.0
        bottom = spans[index][0] if index < len(found) else 1.0
        if bottom - top < 1.2 * usual:
            continue
        box = ink_box(ink, top, bottom, 0.02, 0.98)
        # Low ink is a rule or a speck, not a line of text.
        if box and box[2][1] - box[0][1] > 0.6 * usual:
            result[index] = box
    return result


def _move_numbers(parts: list[str]) -> list[str]:
    """Moves an entry number from the end of a line to the entry it belongs to.

    Reference works start entries like "12 (Name)". PP-OCR often misses such a number,
    so nothing else tells on which line it stands.
    """
    result = list(parts)
    for index in range(len(result) - 1):
        words = result[index].split()
        if len(words) > 1 and words[-1].isdigit() and result[index + 1][:1] == "(":
            result[index] = " ".join(words[:-1])
            result[index + 1] = f"{words[-1]} {result[index + 1]}"
    return result


def was_skipped(line: Line, text: str, script: str) -> bool:
    """Whether PP-OCR clearly read a line that the page's text does not have.

    Vision models sometimes leave out a line or a column without any sign of it.
    text must be normalised.
    """
    own = normalize(line.text, script)
    clear = len(own) >= 5 and (line.confidence or 0) >= 0.8
    return clear and fuzz.partial_ratio(own, text) < 70


def place(
    found: list[Line],
    text: str,
    script: str,
    aspect: float,
    free: dict[int, list[list[float]]] | None = None,
) -> list[Line]:
    """Puts accurate text into the found lines. Confidence is how well they agree."""
    free = free or {}
    parts, loose = align(found, text, script, aspect, free)
    parts = _move_numbers(parts)
    waiting = dict(loose)
    whole = normalize(text, script)
    result = []
    for index in range(len(found) + 1):
        if index in waiting:
            result.append(Line(waiting[index], free.get(index), 0.0))
        if index < len(found) and parts[index]:
            line, part = found[index], parts[index]
            agreement = Levenshtein.normalized_similarity(
                normalize(line.text, script), normalize(part, script)
            )
            result.append(
                Line(part, line.polygon, agreement, line.section, other=line.text)
            )
        elif index < len(found) and was_skipped(found[index], whole, script):
            # Better a line from the weaker reader than none. No certainty at all
            # makes sure that it is marked.
            line = found[index]
            nothing = (0.0,) * len("".join(line.text.split()))
            result.append(replace(line, confidence=0.0, certain=nothing, other=line.text))
    return result


def share_certainty(lines: list[Line], certain: list[float]) -> list[Line]:
    """Hands the certainty of each letter on to the lines the letters were placed in.

    Placing keeps all letters in their order, so they can simply be counted.
    """
    # Lines that the reader skipped already have their own.
    counts = [
        0 if line.certain is not None else len("".join(line.text.split()))
        for line in lines
    ]
    if sum(counts) != len(certain):
        return lines
    result, start = [], 0
    for line, count in zip(lines, counts, strict=True):
        if line.certain is not None:
            result.append(line)
            continue
        own = tuple(certain[start : start + count])
        result.append(replace(line, certain=own))
        start += count
    return result


class PlacedEngine:
    """Text from a whole-page model, positions from PP-OCR."""

    def __init__(self, reader, finder: PaddleEngine):
        self._reader = reader
        self._finder = finder
        self._other: PaddleEngine | None = None

    def supports(self, script: str) -> bool:
        return self._reader.supports(script) and self._finder.supports(script)

    def read(self, image: Image.Image, script: str) -> list[Line]:
        read = self._reader.read(image, script)
        text = "\n".join(line.text for line in read)
        certain = [x for line in read for x in line.certain or ()]
        finder = self._finder
        if script == MIXED:
            # What was read tells which alphabet the lines have to be found in.
            script = main_script([text])
            if not finder.supports(script):
                finder = self._other = self._other or PaddleEngine(5)
        found = finder.read(image, script)
        if not found:
            # No line was found at all, so the whole page is the best place we have.
            page = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
            return [replace(x, polygon=page, confidence=0.0) for x in read]
        free = free_places(found, ink_of(image), script)
        lines = place(found, text, script, image.width / image.height, free)
        return share_certainty(lines, certain)

    def close(self) -> None:
        self._reader.close()
        self._finder.close()
        if self._other:
            self._other.close()


ENGINES = {
    "nuqta-placed": lambda: PlacedEngine(
        VisionEngine("nuqta-small", by_line=False), PaddleEngine(5)
    ),
    "qwen-placed": lambda: PlacedEngine(
        VisionEngine("qwen-vision", by_line=False), PaddleEngine(6)
    ),
    "nemotron-page": NemotronEngine,
    "nemotron-page-full": lambda: NemotronEngine(None),
    "ppocr5": lambda: PaddleEngine(5),
    "ppocr6": lambda: PaddleEngine(6),
    "paddlevl-page": lambda: VisionEngine("paddlevl", by_line=False),
    "paddlevl-lines": lambda: VisionEngine("paddlevl", by_line=True),
    "nuqta-page": lambda: VisionEngine("nuqta", by_line=False),
    "nuqta-lines": lambda: VisionEngine("nuqta", by_line=True),
    "nuqta-small-page": lambda: VisionEngine("nuqta-small", by_line=False),
    "nuqta-small-lines": lambda: VisionEngine("nuqta-small", by_line=True),
    "qwen-page": lambda: VisionEngine("qwen-vision", by_line=False),
    "qwen-lines": lambda: VisionEngine("qwen-vision", by_line=True),
}
