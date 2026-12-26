"""Model files and the settings their authors recommend."""

from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import hf_hub_download

MODELS_DIR = Path(__file__).resolve().parents[3] / "models"


NUQTA_PROMPT = (
    "Transcribe the Arabic text in this image exactly as written. "
    "Include only the diacritics (tashkeel) that are visible in the image."
)


@dataclass(frozen=True)
class Model:
    repo: str
    file: str
    projector: str | None = None
    prompt: str = ""
    page_megapixels: float = 1.0

    def fetch(self) -> tuple[Path, Path | None]:
        def get(name: str) -> Path:
            return Path(hf_hub_download(self.repo, name, cache_dir=MODELS_DIR))

        return get(self.file), get(self.projector) if self.projector else None

    def forget(self) -> int:
        """Deletes this model's downloaded files and returns the bytes freed."""
        folder = MODELS_DIR / f"models--{self.repo.replace('/', '--')}" / "snapshots"
        freed = 0
        for name in filter(None, (self.file, self.projector)):
            for link in folder.glob(f"*/{name}"):
                target = link.resolve()
                if target.exists():
                    freed += target.stat().st_size
                    target.unlink()
                link.unlink(missing_ok=True)
        return freed


MODELS = {
    "paddlevl": Model(
        "PaddlePaddle/PaddleOCR-VL-1.8-GGUF",
        "PaddleOCR-VL-1.8-GGUF.gguf",
        "PaddleOCR-VL-1.8-GGUF-mmproj.gguf",
        "OCR:",
        1.0,
    ),
    "nuqta": Model(
        "SalahALHaismawi/Nuqta-Arabic-OCR-4B-GGUF",
        "nuqta-ocr-4b-Q4_K_M.gguf",
        "nuqta-ocr-4b-mmproj-f16.gguf",
        NUQTA_PROMPT,
        2.4,
    ),
    "nuqta-small": Model(
        "SalahALHaismawi/Nuqta-Arabic-OCR-0.8B-GGUF",
        "nuqta-ocr-0.8b-Q4_K_M.gguf",
        "nuqta-ocr-0.8b-mmproj-f16.gguf",
        NUQTA_PROMPT,
        2.4,
    ),
    "gemma-e4b": Model("ggml-org/gemma-4-E4B-it-GGUF", "gemma-4-E4B-it-Q4_0.gguf"),
    "qwen-4b": Model("ggml-org/Qwen3.5-4B-GGUF", "Qwen3.5-4B-Q4_K_M.gguf"),
    # The same Qwen file as above, plus its image reader.
    "qwen-vision": Model(
        "ggml-org/Qwen3.5-4B-GGUF",
        "Qwen3.5-4B-Q4_K_M.gguf",
        "mmproj-Qwen3.5-4B-Q8_0.gguf",
        "Transcribe the text in this image exactly as written, line by line. "
        "Keep spelling mistakes. Leave out crossed-out words. "
        "Do not translate or explain. Output only the text.",
        2.0,
    ),
    "gemma-e2b-litert": Model(
        "litert-community/gemma-4-E2B-it-litert-lm", "gemma-4-E2B-it.litertlm"
    ),
    "gemma-e2b-ane": Model(
        "litert-community/gemma-4-E2B-it-litert-lm", "gemma-4-E2B-it_coreai_4k.litertlm"
    ),
}
