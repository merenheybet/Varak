"""Finds out how far a scanned page is turned or tilted."""

import statistics
from collections.abc import Callable

import cv2
import numpy as np
from PIL import Image

from ocrllm.ocr.scripts import MIXED, script_of

# Detecting lines needs far less detail than reading them.
_SIDE = 1600
_SAMPLES = 9
_PIECE = 12
# Tilts below this do no harm, and turning a page costs some sharpness.
_LEAST = 0.6
_MOST = 20.0


def turn(image: Image.Image, angle: float) -> Image.Image:
    """Turns the page counterclockwise. The page grows so that nothing is cut off."""
    if not angle:
        return image
    quarters = round(angle / 90)
    if quarters % 4:
        image = image.rotate(90 * (quarters % 4), expand=True)
    rest = angle - 90 * quarters
    if not rest:
        return image
    # Fill the new corners with the paper's own colour, or they would look like ink.
    small = np.asarray(image.resize((64, 64))).reshape(-1, 3)
    paper = tuple(int(x) for x in np.percentile(small, 80, axis=0))
    return image.rotate(
        rest, expand=True, resample=Image.Resampling.BICUBIC, fillcolor=paper
    )


def _long_side(box: np.ndarray) -> tuple[float, float, float]:
    """Length, thickness and angle of a found line. Angles are counted clockwise."""
    first, second = box[1] - box[0], box[2] - box[1]
    if np.linalg.norm(second) > np.linalg.norm(first):
        first, second = second, first
    angle = np.degrees(np.arctan2(first[1], first[0]))
    # A line has no beginning yet, so only the half turn from -45 to 135 matters.
    angle = (angle + 45) % 180 - 45
    return float(np.linalg.norm(first)), float(np.linalg.norm(second)), float(angle)


def _cut(pixels: np.ndarray, box: np.ndarray, angle: float) -> np.ndarray:
    """The line as a level strip."""
    length, thickness, _ = _long_side(box)
    middle = box.mean(axis=0)
    matrix = cv2.getRotationMatrix2D(tuple(map(float, middle)), angle, 1.0)
    # A piece of a long line is enough, and much quicker to read.
    width, height = int(min(length, _PIECE * thickness)), int(thickness * 1.1)
    matrix[:, 2] += np.array([width / 2, height / 2]) - middle
    return cv2.warpAffine(
        pixels, matrix, (width, height), borderMode=cv2.BORDER_REPLICATE
    )


def _both_ways(strip: np.ndarray, engine) -> list[tuple[str, float]]:
    """What the engine reads in the strip as it is, and turned upside down."""
    result = []
    for piece in (strip, np.ascontiguousarray(strip[::-1, ::-1])):
        read = engine(piece, use_det=False, use_cls=False, use_rec=True)
        result.append(("".join(read.txts or ()), sum(read.scores or ())))
    return result


def _guess_script(strips: list[np.ndarray], load) -> str:
    """The alphabet whose model is surest about these lines."""
    best, result = 0.0, "latin"
    for script in ("latin", "greek", "arabic", "japanese"):
        # Every model knows Latin letters, so only its own ones count.
        score = sum(
            max(x for text, x in [("", 0.0), *_both_ways(strip, load(script))]
                if not text or script_of(text) == script)
            for strip in strips
        )
        if score > best:
            best, result = score, script
    return result


def find_angle(image: Image.Image, load: Callable, script: str) -> float:
    """How far to turn the page counterclockwise so that its text stands upright.

    load gives the RapidOCR engine for a script.
    """
    pixels = np.asarray(image)[:, :, ::-1]
    scale = min(1.0, _SIDE / max(image.size))
    small = cv2.resize(pixels, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    detector = load("latin" if script == MIXED else script)
    found = detector(small, use_det=True, use_cls=False, use_rec=False)
    if found.boxes is None:
        return 0.0
    boxes = [np.asarray(box, dtype=float) / scale for box in found.boxes]
    sides = [(*_long_side(box), box) for box in boxes]
    # Short pieces have no clear direction, but tables can consist of short numbers.
    lines = sorted((s for s in sides if s[0] > 2.5 * s[1]), key=lambda s: -s[0])
    if len(lines) < 3:
        return 0.0
    lying = [s for s in lines if s[2] < 45]
    standing = [s for s in lines if s[2] >= 45]
    sideways = sum(s[0] for s in standing) > 2 * sum(s[0] for s in lying)
    chosen = standing if sideways else lying
    if len(chosen) < 3:
        return 0.0
    middle = statistics.median(s[2] for s in chosen[: max(3, len(chosen) // 2)])
    base = 90 if sideways else 0
    tilt = middle - base
    near = sum(abs(s[2] - middle) < 1.5 for s in chosen)
    if abs(tilt) < _LEAST or abs(tilt) > _MOST or near < 0.6 * len(chosen):
        tilt = 0.0

    # Read some lines both ways round. The right way gives surer results, line for
    # line, even in scripts that this engine reads poorly.
    strips = [_cut(pixels, box, angle) for *_, angle, box in chosen[:_SAMPLES]]
    if script == MIXED:
        script = _guess_script(strips[:3], load)
    votes, seen, sure = 0, 0, 0.0
    for strip in strips:
        (_, upright), (_, flipped) = _both_ways(strip, load(script))
        votes += 1 if flipped > upright else -1
        seen += 1
        sure += flipped
        if abs(votes) > _SAMPLES // 2:
            break
    if sideways:
        upside_down = votes > 0
    else:
        # Most pages lie the right way up, and decorated titles can hardly be read either
        # way. So this takes three of four lines, and text that really could be read.
        upside_down = votes >= max(3, seen / 2) and sure / seen > 0.5
    if script == "japanese" and sideways:
        # Lines standing up are normal here. They read from top to bottom.
        base = 0
    # Measured clockwise, so turning by the same amount counterclockwise levels it.
    return round(base + tilt + (180 if upside_down else 0), 1) % 360
