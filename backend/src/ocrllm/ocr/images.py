"""Turns PDF pages and image files into pictures."""

from pathlib import Path

import pypdfium2
from PIL import Image, ImageOps

MAX_SIDE = 3500  # Pixels. Phone scans can claim a paper size of over half a metre.


def page_count(file: Path) -> int:
    if file.suffix.lower() == ".pdf":
        with pypdfium2.PdfDocument(file) as pdf:
            return len(pdf)
    with Image.open(file) as image:
        return getattr(image, "n_frames", 1)


def load_page(file: Path, number: int = 1) -> Image.Image:
    """number counts from 1."""
    if file.suffix.lower() == ".pdf":
        with pypdfium2.PdfDocument(file) as pdf:
            sheet = pdf[number - 1]
            scale = min(300 / 72, MAX_SIDE / max(sheet.get_size()))
            return sheet.render(scale=scale).to_pil().convert("RGB")
    with Image.open(file) as image:
        if number > 1:
            image.seek(number - 1)
        picture = ImageOps.exif_transpose(image).convert("RGB")
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    return picture


def fit_megapixels(image: Image.Image, megapixels: float) -> Image.Image:
    factor = (megapixels * 1_000_000 / (image.width * image.height)) ** 0.5
    return image.resize((round(image.width * factor), round(image.height * factor)))
