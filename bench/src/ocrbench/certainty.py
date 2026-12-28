"""Collects how sure the page-reading models are of each character."""

import time

from ocrbench.pages import load_image
from ocrllm.ocr.images import fit_megapixels
from ocrllm.ocr.llama import LlamaServer
from ocrllm.ocr.models import MODELS


def model_for(script: str) -> str:
    return "nuqta-small" if script == "arabic" else "qwen-vision"


def collect(pages, done: dict, save) -> dict:
    """Reads all pages with a reference text that are not done yet."""
    todo = [p for p in pages if p.truth_text() and p.id not in done]
    for name in ("nuqta-small", "qwen-vision"):
        own = [p for p in todo if model_for(p.script) == name]
        if not own:
            continue
        model = MODELS[name]
        server = LlamaServer(*model.fetch())
        try:
            for page in own:
                image = fit_megapixels(load_image(page), model.page_megapixels)
                start = time.perf_counter()
                text, likely = server.ask_with_certainty(model.prompt, image)
                seconds = time.perf_counter() - start
                rounded = [round(x, 4) for x in likely]
                done[page.id] = {"text": text, "likely": rounded, "seconds": seconds}
                save(done)
                print(f"{page.id}: {len(text)} characters, {seconds:.0f}s", flush=True)
        finally:
            server.close()
    return done
