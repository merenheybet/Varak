"""Reads pages whose language is not known, or that mix several alphabets.

PP-OCR has a separate model for each alphabet, and each is sure of itself only on its
own. So every line goes through all of the small ones, and the surest decides.
"""

from collections.abc import Callable
from dataclasses import replace

import numpy as np
from PIL import Image

from ocrllm.ocr.engines import Line, PaddleEngine, PlacedEngine, VisionEngine, crop
from ocrllm.ocr.layout import reading_order
from ocrllm.ocr.scripts import MIXED, main_script, script_of

_SCRIPTS = ("latin", "greek", "arabic", "japanese")
# From this share of Arabic lines on, the whole page is read by the Arabic model.
_MOSTLY = 0.5
# Lines read for all alphabets, to learn which one the page is mainly written in.
_SAMPLE = 8
# Above this, a line in the page's main alphabet needs no second opinion.
_SURE = 0.9
_CLEAR = 0.1
_TURKISH = set("ğĞşŞıİ")


class MixedEngine:
    def __init__(self, arabic: Callable[[], VisionEngine] | None = None):
        """arabic starts the reader for Arabic, which is loaded only when needed."""
        self._small = PaddleEngine(5)
        self._large = PaddleEngine(6)
        self._start = arabic or (lambda: VisionEngine("nuqta-small", by_line=False))
        self._arabic: VisionEngine | None = None

    def supports(self, script: str) -> bool:
        return script == MIXED

    def _reader(self) -> VisionEngine:
        if self._arabic is None:
            self._arabic = self._start()
        return self._arabic

    def _try(self, pieces, script: str, best: list, places: list[int]) -> None:
        """Lets one model read the pieces at these places, and keeps surer results."""
        read = self._small.recognise([pieces[i] for i in places], script)
        for place, (text, score) in zip(places, read, strict=True):
            # A model may only win with letters of its own alphabet. All of them know
            # digits and Latin letters, so those do not speak for it.
            if text.strip() and script_of(text) == script and score > best[place][2]:
                best[place] = (script, text, score)

    def _choose(self, pieces: list[np.ndarray]) -> list[tuple[str, str, float]]:
        """For each piece: alphabet, text and how sure the best model is."""
        best = [("latin", "", 0.0)] * len(pieces)
        # Most lines of a page share one alphabet, which a few long ones tell.
        shape = [max(p.shape[:2]) / max(1, min(p.shape[:2])) for p in pieces]
        sample = sorted(range(len(pieces)), key=lambda i: -shape[i])[:_SAMPLE]
        for script in _SCRIPTS:
            self._try(pieces, script, best, sample)
        main = main_script([best[i][1] for i in sample])
        self._try(pieces, main, best, [i for i in range(len(pieces)) if i not in sample])
        doubtful = [
            i for i, x in enumerate(best) if x[2] < _SURE and i not in sample
        ]
        for script in _SCRIPTS:
            if script != main:
                others = list(best)
                self._try(pieces, script, others, doubtful)
                for i in doubtful:
                    # Another alphabet has to be clearly surer than the page's own.
                    if others[i][2] > best[i][2] + (_CLEAR if best[i][0] == main else 0):
                        best[i] = others[i]
        return best

    def read(self, image: Image.Image, script: str = MIXED) -> list[Line]:
        polygons, pieces = self._small.find(image)
        if not pieces:
            return []
        chosen = self._choose(pieces)
        aspect = image.width / image.height
        lines = [
            Line(text, polygon, score)
            for polygon, (_, text, score) in zip(polygons, chosen, strict=True)
        ]
        scripts = [name for name, _, _ in chosen]
        arabic = sum(name == "arabic" for name in scripts)
        if arabic >= _MOSTLY * len(lines):
            whole = PlacedEngine(self._reader(), self._small).read(image, "arabic")
            return whole or reading_order(lines, aspect, "arabic")

        turkish = any(_TURKISH & set(line.text) for line in lines)
        for name, wanted in (("japanese", True), ("latin", turkish)):
            places = [i for i, x in enumerate(scripts) if x == name] if wanted else []
            better = self._large.recognise([pieces[i] for i in places], name)
            for place, (text, score) in zip(places, better, strict=True):
                if text.strip():
                    lines[place] = replace(lines[place], text=text, confidence=score)
        for place, name in enumerate(scripts):
            if name == "arabic":
                part = crop(image, lines[place].polygon)
                text = self._reader().read(part, "arabic")
                joined = " ".join(" ".join(line.text.split()) for line in text)
                if joined:
                    lines[place] = replace(lines[place], text=joined)
        lines = [line for line in lines if line.text.strip()]
        return reading_order(lines, aspect, main_script([x.text for x in lines]))

    def close(self) -> None:
        self._small.close()
        self._large.close()
        if self._arabic:
            self._arabic.close()
            self._arabic = None
