"""Nemotron 3.5 Parse: text, blocks, block types and reading order in one model.

Needs PyTorch, so it runs from its own environment.
"""

import re

from PIL import Image

from ocrllm.ocr.models import MODELS_DIR
from ocrllm.ocr.images import fit_megapixels

REPO = "nvidia/Nemotron-3.5-Parse"
END = 2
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


class _FixedMemory:
    """Attention memory of a fixed size.

    The standard one is copied for every new token, which is over 100 times slower
    on Apple GPUs.
    """

    def __init__(self, size: int):
        self._size = size
        self._layers: dict[int, list] = {}

    def get_seq_length(self, *_) -> int:
        return self._layers[0][2] if self._layers else 0

    def update(self, keys, values, layer: int, *_):
        if layer not in self._layers:
            shape = (*keys.shape[:2], self._size, keys.shape[3])
            self._layers[layer] = [keys.new_zeros(shape), values.new_zeros(shape), 0]
        old_keys, old_values, start = self._layers[layer]
        end = start + keys.shape[2]
        old_keys[:, :, start:end] = keys
        old_values[:, :, start:end] = values
        self._layers[layer][2] = end
        return old_keys[:, :, :end], old_values[:, :, :end]


class NemotronEngine:
    def __init__(self, megapixels: float | None = 1.5):
        import torch
        from huggingface_hub import snapshot_download
        from transformers import AutoModel, AutoProcessor

        path = snapshot_download(
            REPO,
            cache_dir=MODELS_DIR,
            allow_patterns=["*.json", "*.py", "model.safetensors", "LICENSE*"],
        )
        self._torch = torch
        self._megapixels = megapixels
        self._device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._model = AutoModel.from_pretrained(
            path, trust_remote_code=True, dtype=torch.bfloat16
        )
        self._model = self._model.to(self._device).eval()
        self._processor = AutoProcessor.from_pretrained(path, trust_remote_code=True)

    def supports(self, script: str) -> bool:
        return True

    def raw(self, image: Image.Image, limit: int = 4096) -> str:
        torch = self._torch
        if self._megapixels:
            image = fit_megapixels(image, self._megapixels)
        inputs = self._processor(
            images=[image], text=PROMPT, return_tensors="pt", add_special_tokens=False
        ).to(self._device)
        ids = inputs["input_ids"]
        words = self._model.config.decoder.vocab_size
        seen = torch.zeros(words, dtype=torch.bool, device=self._device)
        seen[ids[0]] = True
        # One place per image column group and token, with room to spare.
        memory = _FixedMemory(len(inputs["pixel_values"]) // 4 + limit + 16)
        output: list[int] = []
        with torch.inference_mode():
            scores = self._model(
                input_ids=ids,
                pixel_values=inputs["pixel_values"],
                image_sizes=inputs["image_sizes"],
                content_sizes=inputs["content_sizes"],
                past_key_values=memory,
            ).logits[0, -1]
            while len(output) < limit:
                scores = scores.float()
                # The model's own setting: repeated tokens are 1.1 times less likely.
                penalised = torch.where(scores > 0, scores / 1.1, scores * 1.1)
                token = torch.where(seen, penalised, scores).argmax()
                output.append(int(token))
                if output[-1] == END:
                    break
                seen[token] = True
                scores = self._model(
                    input_ids=token.view(1, 1), past_key_values=memory
                ).logits[0, -1]
        if output[-1] != END and limit >= 4096:
            raise RuntimeError("answer was cut off, often a sign of endless repetition")
        return self._processor.batch_decode([output], skip_special_tokens=False)[0]

    def read(self, image: Image.Image, script: str) -> list:
        from ocrllm.ocr.engines import Line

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
