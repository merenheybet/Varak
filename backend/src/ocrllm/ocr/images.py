"""Turns PDF pages and image files into pictures."""

import threading
from pathlib import Path

import pypdfium2
from PIL import Image, ImageOps

MAX_SIDE = 3500  # Pixels. Phone scans can claim a paper size of over half a metre.


# PDFium crashes the whole program if two threads use it at the same time, even for
# different files.
_PDF = threading.Lock()


def page_aspects(file: Path) -> list[float]:
    """Width divided by height of each page, without drawing the pages."""
    if file.suffix.lower() == ".pdf":
        with _PDF, pypdfium2.PdfDocument(file) as pdf:
            sizes = [pdf.get_page_size(index) for index in range(len(pdf))]
        return [width / height for width, height in sizes]
    with Image.open(file) as image:
        # Phones often store a turned picture together with a note to turn it back.
        turned = image.getexif().get(0x0112, 1) >= 5
        result = []
        for index in range(getattr(image, "n_frames", 1)):
            image.seek(index)
            width, height = image.size
            result.append(height / width if turned else width / height)
        return result


def unlock(file: Path, password: str) -> None:
    """Replaces a protected PDF by a copy that needs no password."""
    if file.suffix.lower() != ".pdf":
        return
    copy = file.with_suffix(".unlocked")
    with _PDF, pypdfium2.PdfDocument(file, password=password) as pdf:
        pdf.save(copy, flags=pypdfium2.raw.FPDF_REMOVE_SECURITY)
    copy.replace(file)


def load_page(file: Path, number: int = 1) -> Image.Image:
    """number counts from 1."""
    if file.suffix.lower() == ".pdf":
        with _PDF, pypdfium2.PdfDocument(file) as pdf:
            sheet = pdf[number - 1]
            scale = min(300 / 72, MAX_SIDE / max(sheet.get_size()))
            # A copy, because the drawn page belongs to PDFium.
            return sheet.render(scale=scale).to_pil().convert("RGB").copy()
    with Image.open(file) as image:
        if number > 1:
            image.seek(number - 1)
        picture = ImageOps.exif_transpose(image).convert("RGB")
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    return picture


def fit_megapixels(image: Image.Image, megapixels: float) -> Image.Image:
    factor = (megapixels * 1_000_000 / (image.width * image.height)) ** 0.5
    return image.resize((round(image.width * factor), round(image.height * factor)))
