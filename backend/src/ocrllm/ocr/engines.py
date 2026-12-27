"""OCR engines. Each takes an image and returns lines."""

import statistics
from dataclasses import dataclass

import numpy as np
from rapidfuzz.distance import Levenshtein
from PIL import Image
from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

from ocrllm.ocr.align import align
from ocrllm.ocr.ink import ink_box, ink_of
from ocrllm.ocr.layout import reading_order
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

    def find(self, image: Image.Image) -> tuple[list, list[np.ndarray]]:
        """The places of all lines, and a level picture of each."""
        engine = self.loaded("latin")
        pixels = np.asarray(image)[:, :, ::-1]
        found = engine(pixels, use_det=True, use_cls=False, use_rec=False)
        if found.boxes is None:
            return [], []
        size = np.array([image.width, image.height])
        pieces = engine.crop_text_regions(pixels, found.boxes)
        return [(box / size).tolist() for box in found.boxes], pieces

    def recognise(
        self, pieces: list[np.ndarray], script: str
    ) -> list[tuple[str, float]]:
        """Text and confidence of each piece."""
        if not pieces:
            return []
        result = self.loaded(script).recognize_txt(pieces)
        return [
            (text, float(score))
            for text, score in zip(result.txts, result.scores, strict=True)
        ]

    def read(self, image: Image.Image, script: str) -> list[Line]:
        # RapidOCR keeps the choices of its last call unless all of them are given.
        # Its check for single lines that are upside down (cls) turns many good lines,
        # in Greek and old German print above all. straight.py turns whole pages instead.
        result = self.loaded(script)(
            np.asarray(image)[:, :, ::-1], use_det=True, use_cls=False, use_rec=True
        )
        if result.boxes is None or result.txts is None:
            return []
        size = np.array([image.width, image.height])
        lines = [
            Line(text, (box / size).tolist(), float(score))
            for box, text, score in zip(result.boxes, result.txts, result.scores)
        ]
        return reading_order(lines, image.width / image.height, script)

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
            text = self._server.ask(prompt, page)
            return [Line(t.strip()) for t in text.splitlines() if t.strip()]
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
    result = []
    for index in range(len(found) + 1):
        if index in waiting:
            result.append(Line(waiting[index], free.get(index), 0.0))
        if index < len(found) and parts[index]:
            line, part = found[index], parts[index]
            agreement = Levenshtein.normalized_similarity(
                normalize(line.text, script), normalize(part, script)
            )
            result.append(Line(part, line.polygon, agreement, line.section))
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
        text = "\n".join(line.text for line in self._reader.read(image, script))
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
            return [Line(x, page, 0.0) for x in text.splitlines() if x.strip()]
        free = free_places(found, ink_of(image), script)
        return place(found, text, script, image.width / image.height, free)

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
