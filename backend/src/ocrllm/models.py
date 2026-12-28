"""The language models behind the chat, loaded only while they are needed."""

from collections.abc import Iterator

from ocrllm import neural
from ocrllm.assistant import CONTEXT_BYTES, Loaded
from ocrllm.ocr.llama import LlamaServer
from ocrllm.ocr.models import MODELS
from ocrllm.remote import connect
from ocrllm.settings import Settings
from ocrllm.worker import LARGE

# Compares lines with the scan. It is also the chat model where there is no Neural Engine.
# As such it got 52 of 54 test requests right. Gemma E2B on the Neural Engine got 46, but
# it needs almost no graphics power, so it can always be on.
MODEL = "qwen-vision"
IDLE_SECONDS = 300
# OCR with a smaller model takes the memory if the chat has been quiet for this long.
QUIET_SECONDS = 45


class LocalModel:
    constrained = True

    def __init__(self, loaded: Loaded, chat: neural.NeuralModel | None):
        self._loaded = loaded
        self._chat = chat
        # The model on the Neural Engine takes in less text at once.
        self.context_bytes = 6500 if chat else CONTEXT_BYTES

    def ask(self, prompt: str, image=None, schema: dict | None = None) -> str:
        if image is None and schema and self._chat:
            return self._chat.ask(prompt, schema)
        return self._loaded.use(lambda model: model.ask(prompt, image, schema))

    def write(self, prompt: str) -> Iterator[str]:
        if self._chat:
            yield from self._chat.write(prompt)
            return
        with self._loaded.hold() as model:
            yield from model.write(prompt)


class Models:
    def __init__(self, settings: Settings, make_room=lambda: None):
        """make_room frees the memory of the OCR process."""
        self._settings = settings

        def load():
            make_room()
            return LlamaServer(*MODELS[MODEL].fetch())

        self._model = Loaded(load, IDLE_SECONDS)
        self._chat = neural.NeuralModel() if neural.available() else None
        self._local = LocalModel(self._model, self._chat)

    def helper(self, name: str):
        """The model for "local", "server" or "cloud"."""
        return self._local if name == "local" else connect(self._settings.private(name))

    def state(self) -> dict:
        return {
            "always_on": self._chat is not None,
            "ready": self._chat.ready if self._chat else self._model.loaded,
        }

    def prepare(self) -> None:
        if self._chat:
            self._chat.prepare()
        else:
            self._model.use(lambda model: None)

    def make_way(self, engine: str) -> None:
        """Called before OCR reads a page. Two large models never run together."""
        if engine in LARGE:
            self._model.close()
        elif engine == "nuqta-placed":
            self._model.close_if_quiet(QUIET_SECONDS)

    def close(self) -> None:
        self._model.close()
        if self._chat:
            self._chat.close()
