"""Finds words that were marked with a highlighter on the page itself."""

import cv2
import numpy as np
from PIL import Image

_SIDE = 1600
# Distance in colour from the paper, in Lab units, from which a spot counts as marked.
_COLOURED = 14.0
# This much of a word's background has to be marked. Coloured pens cover far less.
_COVERED = 0.55
# Highlighters are lighter than writing, so darker spots tell nothing.
_LIGHT = 0.72
# Angle in the plane of Lab colours up to which each colour goes. The borders lie midway
# between typical highlighter colours.
_COLOURS = (
    (10, "pink"),
    (46, "red"),
    (91, "orange"),
    (112, "yellow"),
    (190, "green"),
    (287, "blue"),
    (328, "purple"),
    (360, "pink"),
)


class Markers:
    """The marked areas of one page."""

    def __init__(self, image: Image.Image):
        small = image.convert("RGB")
        small.thumbnail((_SIDE, _SIDE))
        lab = cv2.cvtColor(np.asarray(small, np.float32) / 255, cv2.COLOR_RGB2LAB)
        light = lab[..., 0]
        # The paper is what most of the light part of the page looks like.
        bright = light >= np.percentile(light, 60)
        paper = np.median(lab[bright], axis=0)
        self._light = light > _LIGHT * paper[0]
        self._away = lab[..., 1:] - paper[1:]
        self._coloured = np.hypot(self._away[..., 0], self._away[..., 1]) > _COLOURED
        # Without a noticeable area, there is nothing to look for.
        self.any = bool((self._coloured & self._light).mean() > 0.0005)

    def colour(self, polygon: list) -> str | None:
        """The colour that this place is marked with, if it is."""
        height, width = self._light.shape
        corners = np.array([[x * width, y * height] for x, y in polygon])
        left, top = np.floor(corners.min(axis=0)).astype(int)
        right, bottom = np.ceil(corners.max(axis=0)).astype(int)
        # The upper and lower edge often belong to the lines above and below.
        inset = (bottom - top) // 6
        area = np.s_[max(0, top + inset) : bottom - inset, max(0, left) : right]
        background = self._light[area]
        if background.sum() < 12:
            return None
        coloured = self._coloured[area] & background
        if coloured.sum() < _COVERED * background.sum():
            return None
        a, b = np.median(self._away[area][coloured], axis=0)
        angle = np.degrees(np.arctan2(b, a)) % 360
        return next(name for limit, name in _COLOURS if angle <= limit)
