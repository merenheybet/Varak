"""Test page list and image loading."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

import pypdfium2
from PIL import Image, ImageOps

SCRIPTS = {"latin", "greek", "arabic", "japanese"}
KINDS = {"print", "handwritten"}


@dataclass(frozen=True)
class Page:
    id: str
    file: Path
    script: str
    kind: str
    number: int
    truth: Path

    def truth_text(self) -> str | None:
        if not self.truth.exists():
            return None
        return self.truth.read_text("utf-8").strip() or None


def load_manifest(path: Path) -> list[Page]:
    pages, seen = [], set()
    for raw in tomllib.loads(path.read_text("utf-8")).get("page", []):
        page = Page(
            id=raw["id"],
            file=path.parent / raw["file"],
            script=raw["script"],
            kind=raw["kind"],
            number=raw.get("number", 1),
            truth=path.parent / "truth" / f"{raw['id']}.txt",
        )
        if page.id in seen:
            raise ValueError(f"duplicate id: {page.id}")
        if page.script not in SCRIPTS or page.kind not in KINDS:
            raise ValueError(f"{page.id}: unknown script or kind")
        if not page.file.exists():
            raise ValueError(f"{page.id}: missing file {page.file}")
        seen.add(page.id)
        pages.append(page)
    return pages


def load_image(page: Page) -> Image.Image:
    if page.file.suffix.lower() == ".pdf":
        with pypdfium2.PdfDocument(page.file) as pdf:
            return pdf[page.number - 1].render(scale=300 / 72).to_pil().convert("RGB")
    with Image.open(page.file) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def fit_megapixels(image: Image.Image, megapixels: float) -> Image.Image:
    factor = (megapixels * 1_000_000 / (image.width * image.height)) ** 0.5
    return image.resize((round(image.width * factor), round(image.height * factor)))
