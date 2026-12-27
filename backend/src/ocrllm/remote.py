"""Models that run somewhere else. Used only when the user has chosen them."""

import base64
import io
from collections.abc import Iterator

import anthropic
import httpx
from PIL import Image

from ocrllm.ocr.images import fit_megapixels
from ocrllm.ocr.llama import chat_payload, read_stream

READ_PAGE = """Transcribe the text on this page exactly as written, line by line, in \
reading order. Start a new line where the page starts one. Keep old spellings, old \
character forms and spelling mistakes. Leave out crossed-out words. Do not translate or \
explain. Output only the text."""
MEGAPIXELS = 2.4


class RemoteError(RuntimeError):
    """A problem the user can do something about, in plain words."""


class ServerModel:
    """Any server with an OpenAI-style API, such as llama-server on another computer."""

    # Such servers can be held to a strict answer format.
    constrained = True

    def __init__(self, config: dict, transport: httpx.BaseTransport | None = None):
        headers = {"Authorization": f"Bearer {config['key']}"} if config["key"] else {}
        self._model = config["model"]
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
            raise RemoteError(f"The server at {host} cannot be reached") from problem
        _check(answer)
        return answer

    def models(self) -> list[str]:
        return [m["id"] for m in self._send("GET", "/v1/models").json()["data"]]

    def _payload(self, prompt, image=None, schema=None) -> dict:
        payload = chat_payload(prompt, image, schema)
        if self._model:
            payload["model"] = self._model
        return payload

    def ask(self, prompt: str, image=None, schema: dict | None = None) -> str:
        payload = self._payload(prompt, image, schema)
        choice = self._send("POST", "/v1/chat/completions", json=payload).json()[
            "choices"
        ][0]
        if choice.get("finish_reason") == "length":
            raise RemoteError("The answer was cut off")
        return choice["message"]["content"]

    def write(self, prompt: str) -> Iterator[str]:
        payload = self._payload(prompt) | {"stream": True}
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
    if answer.status_code == 404:
        raise RemoteError("The server does not know this model or address")
    if answer.is_error:
        raise RemoteError(f"The server answered with error {answer.status_code}")


class ClaudeModel:
    # Claude copies words reliably, and long lists of allowed words slow it down.
    constrained = False

    def __init__(self, config: dict, client: anthropic.Anthropic | None = None):
        if not config["key"] and client is None:
            raise RemoteError("Please enter an API key for Claude in the settings")
        self._model = config["model"]
        self._client = client or anthropic.Anthropic(api_key=config["key"], timeout=300)

    def _request(self, prompt: str, image=None, schema=None) -> dict:
        content: list[dict] = []
        if image is not None:
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            data = base64.standard_b64encode(buffer.getvalue()).decode()
            source = {"type": "base64", "media_type": "image/png", "data": data}
            content.append({"type": "image", "source": source})
        content.append({"type": "text", "text": prompt})
        output: dict = {"effort": "low"}
        if schema:
            output["format"] = {"type": "json_schema", "schema": schema}
        return {
            "model": self._model,
            "max_tokens": 16000,
            "messages": [{"role": "user", "content": content}],
            "output_config": output,
            # If a safety check declines a page by mistake, another model takes over.
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }

    def models(self) -> list[str]:
        with _plain_errors():
            return [self._client.models.retrieve(self._model).id]

    def ask(self, prompt: str, image=None, schema: dict | None = None) -> str:
        with _plain_errors():
            answer = self._client.beta.messages.create(
                **self._request(prompt, image, schema)
            )
        if answer.stop_reason != "end_turn":
            reasons = {
                "refusal": "Claude declined this page",
                "max_tokens": "The answer was cut off",
            }
            raise RemoteError(
                reasons.get(answer.stop_reason, "Claude gave no usable answer")
            )
        return [b.text for b in answer.content if b.type == "text"][-1]

    def write(self, prompt: str) -> Iterator[str]:
        with (
            _plain_errors(),
            self._client.beta.messages.stream(**self._request(prompt)) as stream,
        ):
            yield from stream.text_stream
            if stream.get_final_message().stop_reason == "refusal":
                raise RemoteError("Claude declined to answer this")

    def close(self) -> None:
        self._client.close()


class _plain_errors:
    def __enter__(self):
        return self

    def __exit__(self, kind, problem, _):
        if problem is None:
            return
        if isinstance(problem, anthropic.AuthenticationError):
            text = "Claude did not accept the API key"
        elif isinstance(problem, anthropic.PermissionDeniedError):
            text = "This API key may not use this model"
        elif isinstance(problem, anthropic.NotFoundError):
            text = "Claude does not know this model name"
        elif isinstance(problem, anthropic.RateLimitError):
            text = "Claude's usage limit is reached. Please try again later"
        elif isinstance(problem, anthropic.APIStatusError):
            text = f"Claude answered: {problem.message}"[:300]
        elif isinstance(problem, anthropic.APIConnectionError):
            text = "Claude cannot be reached. Is this computer online?"
        else:
            return
        raise RemoteError(text) from problem


def connect(config: dict):
    if config["kind"] == "claude":
        return ClaudeModel(config)
    if not config["url"]:
        raise RemoteError("Please enter the address of your server in the settings")
    return ServerModel(config)


class RemoteReader:
    """Reads whole pages for PlacedEngine, which finds the positions on this computer."""

    def __init__(self, config: dict):
        self._model = connect(config)

    def supports(self, script: str) -> bool:
        return True

    def read(self, image: Image.Image, script: str) -> list:
        from ocrllm.ocr.engines import Line

        if image.width * image.height > MEGAPIXELS * 1_000_000:
            image = fit_megapixels(image, MEGAPIXELS)
        text = self._model.ask(READ_PAGE, image)
        return [Line(row.strip()) for row in text.splitlines() if row.strip()]

    def close(self) -> None:
        self._model.close()


def flat_schema(actions: list[str]) -> dict:
    """The answer format for models that need no list of allowed words."""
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


