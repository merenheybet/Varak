"""Model files and the settings their authors recommend."""

import os
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import hf_hub_download
from platformdirs import user_data_dir

_CHECKOUT = Path(__file__).resolve().parents[4] / "models"


def _models_dir() -> Path:
    if chosen := os.environ.get("OCRLLM_MODELS"):
        return Path(chosen)
    # In a source checkout, models are kept beside the code.
    if (_CHECKOUT.parent / "backend").is_dir():
        return _CHECKOUT
    return Path(user_data_dir("OCRLLM", appauthor=False)) / "models"


MODELS_DIR = _models_dir()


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


# Finds headings, columns, tables and figures, and their reading order.
BLOCKS = Model("PaddlePaddle/PP-DocLayoutV4_onnx", "inference.onnx")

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
    "qwen-chat": Model("ggml-org/Qwen3.5-0.8B-GGUF", "Qwen3.5-0.8B-Q8_0.gguf"),
    "qwen-chat-2b": Model("unsloth/Qwen3.5-2B-GGUF", "Qwen3.5-2B-Q4_K_M.gguf"),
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
