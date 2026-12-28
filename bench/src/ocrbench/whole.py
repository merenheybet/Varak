"""The app's own two ways of reading, with the language left open."""

from ocrllm.ocr.engines import PaddleEngine
from ocrllm.ocr.mixed import AccurateEngine, MixedEngine
from ocrllm.ocr.scripts import MIXED
from ocrllm.ocr.straight import find_angle, turn


class Whole:
    """Puts the page upright and reads it, as the app does."""

    def __init__(self, engine):
        self._engine = engine
        self._level = PaddleEngine(5)

    def supports(self, script: str) -> bool:
        return True

    def read(self, image, script: str) -> list:
        image = turn(image, find_angle(image, self._level.loaded, MIXED))
        return self._engine.read(image, MIXED)

    def close(self) -> None:
        self._engine.close()
        self._level.close()


WHOLE = {
    "app-fast": lambda: Whole(MixedEngine()),
    "app-accurate": lambda: Whole(AccurateEngine()),
}
