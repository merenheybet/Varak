"""Models that run somewhere else. Used only when the user has chosen them."""

import time
from collections.abc import Callable, Iterator
from contextlib import nullcontext

import httpx
from PIL import Image

from ocrllm.ocr.images import fit_megapixels
from ocrllm.ocr.llama import chat_payload, read_stream, spread
from ocrllm.ocr.models import MODELS

READ_PAGE = """Transcribe the text on this page exactly as written, line by line, in \
reading order. Start a new line where the page starts one. Keep old spellings, old \
character forms and spelling mistakes. Leave out crossed-out words. Do not translate or \
explain. Output only the text."""
MEGAPIXELS = 2.4


class RemoteError(RuntimeError):
    """A problem the user can do something about, in plain words."""


class Offline(RemoteError):
    """The server is gone, which says nothing about the page that was sent."""


def _gone(host: str, problem: httpx.TransportError) -> RemoteError:
    # A page that takes too long is a problem of that page.
    kind = RemoteError if isinstance(problem, httpx.ReadTimeout) else Offline
    return kind(f"The server at {host} cannot be reached")


class ServerModel:
    """Any server with an OpenAI-style API: llama-server on another computer, or a cloud."""

    def __init__(self, config: dict, transport: httpx.BaseTransport | None = None):
        headers = {"Authorization": f"Bearer {config['key']}"} if config["key"] else {}
        self._model = config["model"]
        # llama.cpp can be held to a strict answer format. Cloud services differ in what
        # they accept, so they get only the common part and a simple format.
        self.constrained = config.get("kind") != "cloud"
        self._client = httpx.Client(
            base_url=config["url"],
            headers=headers,
            timeout=httpx.Timeout(600, connect=10),
            transport=transport,
        )

    def _send(self, method: str, path: str, **options) -> httpx.Response:
        try:
            answer = self._client.request(method, path, **options)
        except httpx.TransportError as problem:
            host = self._client.base_url.host
            raise _gone(host, problem) from problem
        _check(answer)
        return answer

    def models(self) -> list[str]:
        return [m["id"] for m in self._send("GET", "/v1/models").json()["data"]]

    def pages_at_once(self) -> int:
        """How many pages the server reads together. Only our own script tells."""
        offered = self._send("GET", "/v1/models", timeout=5).json()["data"]
        return max([1, *(int(m.get("pages_at_once") or 1) for m in offered)])

    def _payload(self, prompt, image=None, schema=None) -> dict:
        payload = chat_payload(prompt, image, schema)
        if self._model:
            payload["model"] = self._model
        if not self.constrained:
            del payload["chat_template_kwargs"]
        return payload

    def _complete(self, payload: dict) -> dict:
        """Leaves out options one by one that a cloud service turns down."""
        path = "/v1/chat/completions"
        if self.constrained:
            return self._send("POST", path, json=payload).json()
        for option in (None, "temperature", "response_format", "max_tokens"):
            if option:
                payload.pop(option, None)
            answer = self._client_post(path, payload)
            if answer.status_code != 400:
                break
        _check(answer)
        return answer.json()

    def _client_post(self, path: str, payload: dict) -> httpx.Response:
        try:
            return self._client.post(path, json=payload)
        except httpx.TransportError as problem:
            host = self._client.base_url.host
            raise _gone(host, problem) from problem

    def ask(self, prompt: str, image=None, schema: dict | None = None) -> str:
        payload = self._payload(prompt, image, schema)
        choice = self._complete(payload)["choices"][0]
        if choice.get("finish_reason") == "length":
            raise RemoteError("The answer was cut off")
        text = choice["message"]["content"] or ""
        if schema and not self.constrained:
            # Without a strict format, there may be words around the JSON.
            text = text[text.find("{") : text.rfind("}") + 1]
            if not text:
                raise RemoteError("The model gave no usable answer")
        return text

    def ask_with_certainty(self, prompt: str, image=None) -> tuple[str, list[float] | None]:
        """The answer, and how sure the model was of each character, if it tells."""
        choice = self._complete(self._payload(prompt, image) | {"logprobs": True})[
            "choices"
        ][0]
        if choice.get("finish_reason") == "length":
            raise RemoteError("The answer was cut off")
        text = choice["message"]["content"] or ""
        pieces = (choice.get("logprobs") or {}).get("content")
        return text, spread(text, pieces) if pieces else None

    def write(self, prompt: str) -> Iterator[str]:
        payload = self._payload(prompt) | {"stream": True}
        if not self.constrained:
            # The options that some cloud services turn down.
            del payload["temperature"], payload["max_tokens"]
        try:
            with self._client.stream(
                "POST", "/v1/chat/completions", json=payload
            ) as answer:
                if answer.is_error:
                    answer.read()
                _check(answer)
                yield from read_stream(answer.iter_lines())
        except httpx.TransportError as problem:
            raise RemoteError("The connection to the server was lost") from problem

    def close(self) -> None:
        self._client.close()


def _check(answer: httpx.Response) -> None:
    if answer.status_code in (401, 403):
        raise RemoteError("The server did not accept the key")
    if answer.status_code == 402:
        raise RemoteError("The account at this server has no credit left")
    if answer.status_code == 429:
        raise RemoteError("The server is busy or its limit is reached. Try again later")
    if answer.status_code == 404:
        raise RemoteError("The server does not know this model or address")
    if answer.is_error:
        raise RemoteError(f"The server answered with error {answer.status_code}")


def connect(config: dict, transport=None) -> ServerModel:
    if not config["url"]:
        raise RemoteError("Please enter the address of this server in the settings")
    return ServerModel(config, transport)


class RemoteReader:
    """Reads whole pages for PlacedEngine, which finds the positions on this computer."""

    def __init__(
        self,
        config: dict,
        wanted: str = "qwen-vision",
        transport=None,
        waiting: Callable = nullcontext,
    ):
        """wanted is the model that would read the page on this computer.

        waiting() surrounds the wait for an answer, so that other work can go on.
        """
        self._waiting = waiting
        self._prompt, self._megapixels = READ_PAGE, MEGAPIXELS
        self._certain = config.get("kind") == "server"
        if wanted.startswith("nuqta") and self._certain:
            offered = connect(config, transport)
            try:
                name = next((x for x in offered.models() if "nuqta" in x.lower()), None)
            finally:
                offered.close()
            if name:
                own = MODELS[wanted]
                config = config | {"model": name}
                self._prompt, self._megapixels = own.prompt, own.page_megapixels
        self._model = connect(config, transport)

    def supports(self, script: str) -> bool:
        return True

    def read(self, image: Image.Image, script: str) -> list:
        from ocrllm.ocr.engines import lines_of

        if image.width * image.height > self._megapixels * 1_000_000:
            image = fit_megapixels(image, self._megapixels)
        with self._waiting():
            if self._certain:
                answer = self._model.ask_with_certainty(self._prompt, image)
            else:
                answer = self._model.ask(self._prompt, image), None
        return lines_of(*answer)

    def close(self) -> None:
        self._model.close()


def flat_schema(actions: list[str]) -> dict:
    """The simple answer format, which every service understands."""
    text = {"type": "string"}
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": actions},
            "find": text,
            "replace": text,
        },
        "required": ["action", "find", "replace"],
        "additionalProperties": False,
    }


def pages_at_once(settings) -> Callable[[str], int]:
    """Asks a server how many pages it wants at once, but not before every page."""
    known: dict[tuple, tuple[float, int]] = {}

    def ask(name: str) -> int:
        if name != "server":
            # Cloud services count and limit requests, so they get one after the other.
            return 1
        config = settings.private(name)
        key = config["url"], config["key"]
        until, count = known.get(key, (0.0, 1))
        if time.monotonic() > until:
            try:
                server = connect(config)
                try:
                    together = server.pages_at_once()
                finally:
                    server.close()
                # While the server reads some pages, the next ones are made ready.
                count = 2 * together if together > 1 else 1
            except (RemoteError, KeyError, ValueError, TypeError):
                count = 1
            known[key] = time.monotonic() + 60, count
        return count

    return ask
