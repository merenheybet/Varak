"""OCR engines. Each takes an image and returns lines."""

from dataclasses import dataclass

import numpy as np
from rapidfuzz.distance import Levenshtein
from PIL import Image
from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

from ocrllm.ocr.align import align
from ocrllm.ocr.layout import reading_order
from ocrllm.ocr.llama import LlamaServer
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

    def read(self, image: Image.Image, script: str) -> list[Line]:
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
        result = self._loaded[script](np.asarray(image)[:, :, ::-1])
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


def place(found: list[Line], text: str, script: str, aspect: float) -> list[Line]:
    """Puts accurate text into the found lines. Confidence is how well they agree."""
    result = []
    for line, part in zip(found, align(found, text, script, aspect), strict=True):
        if part:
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

    def supports(self, script: str) -> bool:
        return self._reader.supports(script) and self._finder.supports(script)

    def read(self, image: Image.Image, script: str) -> list[Line]:
        found = self._finder.read(image, script)
        text = "\n".join(line.text for line in self._reader.read(image, script))
        return place(found, text, script, image.width / image.height)

    def close(self) -> None:
        self._reader.close()
        self._finder.close()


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
