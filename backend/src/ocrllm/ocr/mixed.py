"""Reads pages whose language is not known, or that mix several alphabets.

PP-OCR has a separate model for each alphabet, and each is sure of itself only on its
own. So every line goes through all of the small ones, and the surest decides.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import NamedTuple

import numpy as np
from PIL import Image

from ocrllm.ocr.blocks import in_order
from ocrllm.ocr.engines import (
    Line,
    PaddleEngine,
    PlacedEngine,
    Reading,
    VisionEngine,
    crop,
)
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


class Guess(NamedTuple):
    script: str
    reading: Reading


def _try(engine, pieces, script: str, best: list[Guess], places: list[int]) -> None:
    """Lets one model read the pieces at these places, and keeps surer results."""
    read = engine.recognise([pieces[i] for i in places], script)
    for place, reading in zip(places, read, strict=True):
        # A model may only win with letters of its own alphabet. All of them know
        # digits and Latin letters, so those do not speak for it.
        own = reading.text.strip() and script_of(reading.text) == script
        if own and reading.confidence > best[place].reading.confidence:
            best[place] = Guess(script, reading)


def _sample(engine, pieces: list[np.ndarray]) -> tuple[list[Guess], list[int], str]:
    """Reads a few long lines for all alphabets, to learn the page's main one."""
    best = [Guess("latin", Reading("", 0.0))] * len(pieces)
    shape = [max(p.shape[:2]) / max(1, min(p.shape[:2])) for p in pieces]
    sample = sorted(range(len(pieces)), key=lambda i: -shape[i])[:_SAMPLE]
    for script in _SCRIPTS:
        _try(engine, pieces, script, best, sample)
    return best, sample, main_script([best[i].reading.text for i in sample])


def choose(engine, pieces: list[np.ndarray]) -> list[Guess]:
    """The alphabet of each piece, and what the surest model read."""
    best, sample, main = _sample(engine, pieces)
    rest = [i for i in range(len(pieces)) if i not in sample]
    _try(engine, pieces, main, best, rest)
    doubtful = [i for i in rest if best[i].reading.confidence < _SURE]
    for script in _SCRIPTS:
        if script == main:
            continue
        others = list(best)
        _try(engine, pieces, script, others, doubtful)
        for i in doubtful:
            # Another alphabet has to be clearly surer than the page's own.
            lead = _CLEAR if best[i].script == main else 0
            if others[i].reading.confidence > best[i].reading.confidence + lead:
                best[i] = others[i]
    return best


class MixedEngine:
    """Fast reading: PP-OCR, and the Arabic model only for Arabic."""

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

    def read(self, image: Image.Image, script: str = MIXED) -> list[Line]:
        polygons, pieces = self._small.find(image)
        if not pieces:
            return []
        chosen = choose(self._small, pieces)
        lines = [
            Line(x.text, polygon, x.confidence, certain=x.certain)
            for polygon, (_, x) in zip(polygons, chosen, strict=True)
        ]
        scripts = [guess.script for guess in chosen]
        arabic = sum(name == "arabic" for name in scripts)
        if arabic >= _MOSTLY * len(lines):
            whole = PlacedEngine(self._reader(), self._small).read(image, "arabic")
            return whole or in_order(image, lines, "arabic")

        turkish = any(_TURKISH & set(line.text) for line in lines)
        for name, wanted in (("japanese", True), ("latin", turkish)):
            places = [i for i, x in enumerate(scripts) if x == name] if wanted else []
            better = self._large.recognise([pieces[i] for i in places], name)
            for place, x in zip(places, better, strict=True):
                if x.text.strip():
                    lines[place] = Line(
                        x.text, lines[place].polygon, x.confidence, certain=x.certain
                    )
        for place, name in enumerate(scripts):
            if name == "arabic":
                part = crop(image, lines[place].polygon)
                read = self._reader().read(part, "arabic")
                joined = " ".join(" ".join(x.text.split()) for x in read)
                if joined:
                    certain = tuple(x for line in read for x in line.certain or ())
                    lines[place] = replace(lines[place], text=joined, certain=certain)
        lines = [line for line in lines if line.text.strip()]
        return in_order(image, lines, main_script([x.text for x in lines]))

    def close(self) -> None:
        self._small.close()
        self._large.close()
        if self._arabic:
            self._arabic.close()
            self._arabic = None


class AccurateEngine:
    """Accurate reading: a vision model reads the whole page in one pass."""

    def __init__(self, start: Callable[[str], VisionEngine] | None = None):
        self._small = PaddleEngine(5)
        self._large = PaddleEngine(6)
        self._start = start or (lambda name: VisionEngine(name, by_line=False))
        self._name = ""
        self._reader: VisionEngine | None = None

    def supports(self, script: str) -> bool:
        return True

    def _load(self, name: str) -> VisionEngine:
        if self._reader is None or name != self._name:
            # Never two of these in memory at the same time.
            self._stop()
            self._reader, self._name = self._start(name), name
        return self._reader

    def read(self, image: Image.Image, script: str) -> list[Line]:
        if script == MIXED:
            _, pieces = self._small.find(image)
            script = _sample(self._small, pieces)[2] if pieces else "latin"
        reader = self._load("nuqta-small" if script == "arabic" else "qwen-vision")
        finder = self._large if self._large.supports(script) else self._small
        return PlacedEngine(reader, finder).read(image, script)

    def _stop(self) -> None:
        if self._reader:
            self._reader.close()
            self._reader = None

    def close(self) -> None:
        self._stop()
        self._small.close()
        self._large.close()


class OutsideEngine(AccurateEngine):
    """The same with readers on another computer, for several pages at a time."""

    def __init__(self, start: Callable[[str], VisionEngine]):
        super().__init__(start)
        self._readers: dict[str, VisionEngine] = {}

    def _load(self, name: str) -> VisionEngine:
        # They take no memory here, and another page may still be using one.
        if name not in self._readers:
            self._readers[name] = self._start(name)
        return self._readers[name]

    def _stop(self) -> None:
        for reader in self._readers.values():
            reader.close()
        self._readers.clear()
