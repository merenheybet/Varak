"""Test page list and image loading."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from ocrllm.ocr.images import load_page
from PIL import Image

SCRIPTS = {
    "en": "latin",
    "de": "latin",
    "tr": "latin",
    "el": "greek",
    "ar": "arabic",
    "ja": "japanese",
}
KINDS = {"print", "handwritten"}


@dataclass(frozen=True)
class Page:
    id: str
    file: Path
    language: str
    kind: str
    number: int
    truth: Path

    @property
    def script(self) -> str:
        return SCRIPTS[self.language]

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
            language=raw["language"],
            kind=raw["kind"],
            number=raw.get("number", 1),
            truth=path.parent / "truth" / f"{raw['id']}.txt",
        )
        if page.id in seen:
            raise ValueError(f"duplicate id: {page.id}")
        if page.language not in SCRIPTS or page.kind not in KINDS:
            raise ValueError(f"{page.id}: unknown language or kind")
        if not page.file.exists():
            raise ValueError(f"{page.id}: missing file {page.file}")
        seen.add(page.id)
        pages.append(page)
    return pages


def load_image(page: Page) -> Image.Image:
    return load_page(page.file, page.number)
