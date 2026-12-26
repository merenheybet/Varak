"""Nemotron 3.5 Parse: text, blocks, block types and reading order in one model.

Needs PyTorch, so it runs from its own environment.
"""

import re

from PIL import Image

from ocrbench.models import MODELS_DIR

REPO = "nvidia/Nemotron-3.5-Parse"
PROMPT = "</s><s><predict_bbox><predict_classes><output_plain><predict_text_in_pic>"
_BLOCK = re.compile(
    r"<x_([\d.]+)><y_([\d.]+)>(.*?)<x_([\d.]+)><y_([\d.]+)><class_([^>]+)>", re.S
)


def parse_blocks(raw: str) -> list[tuple[list[float], str, str]]:
    """Returns (box, type, text) for each block, in reading order."""
    return [
        ([float(x1), float(y1), float(x2), float(y2)], kind, text.strip())
        for x1, y1, text, x2, y2, kind in _BLOCK.findall(raw)
    ]


class NemotronEngine:
    def __init__(self):
        import torch
        from huggingface_hub import snapshot_download
        from transformers import AutoModel, AutoProcessor, GenerationConfig

        path = snapshot_download(
            REPO,
            cache_dir=MODELS_DIR,
            allow_patterns=["*.json", "*.py", "model.safetensors", "LICENSE*"],
        )
        self._torch = torch
        self._device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._model = AutoModel.from_pretrained(
            path, trust_remote_code=True, dtype=torch.bfloat16
        )
        self._model = self._model.to(self._device).eval()
        self._processor = AutoProcessor.from_pretrained(path, trust_remote_code=True)
        self._settings = GenerationConfig.from_pretrained(path)
        self._settings.max_new_tokens = 4096
        self._settings.do_sample = False

    def supports(self, script: str) -> bool:
        return True

    def raw(self, image: Image.Image) -> str:
        inputs = self._processor(
            images=[image], text=PROMPT, return_tensors="pt", add_special_tokens=False
        ).to(self._device)
        with self._torch.inference_mode():
            output = self._model.generate(**inputs, generation_config=self._settings)
        return self._processor.batch_decode(output, skip_special_tokens=False)[0]

    def read(self, image: Image.Image, script: str) -> list:
        from ocrbench.engines import Line

        # Boxes are kept as the model gives them, relative to its padded input.
        lines = []
        for (x1, y1, x2, y2), kind, text in parse_blocks(self.raw(image)):
            polygon = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
            for part in text.splitlines():
                if part.strip():
                    lines.append(Line(part.strip(), polygon, None, kind))
        return lines

    def close(self) -> None:
        del self._model
        if self._device == "mps":
            self._torch.mps.empty_cache()
