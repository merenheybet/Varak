"""Runs one model in a local llama-server and talks to it."""

import base64
import io
import json
import math
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

import httpx
from PIL import Image


# Small batches keep each GPU task short, so the screen can update in between.
# On an M4 this cut the longest wait from 175 to 26 ms at the same speed and with
# identical text. Lower process priority and pauses did not help.
SMOOTH = ("-ub", "64")


def chat_payload(
    prompt: str, image: Image.Image | None = None, schema: dict | None = None
) -> dict:
    content: list[dict] = []
    if image is not None:
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        data = base64.b64encode(buffer.getvalue()).decode()
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}
        )
    content.append({"type": "text", "text": prompt})
    payload = {
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,
        "max_tokens": 4096,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if schema is not None:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "result", "strict": True, "schema": schema},
        }
    return payload


def spread(text: str, pieces: list[dict]) -> list[float]:
    """Gives each character of text the likelihood of its piece.

    Pieces can hold parts of a character, so they are matched by their bytes. Without
    a clean match everything counts as certain, rather than marking wrong places.
    """
    raw, each = b"", []
    for piece in pieces:
        data = piece.get("bytes")
        data = piece["token"].encode() if data is None else bytes(data)
        raw += data
        each += [math.exp(piece["logprob"])] * len(data)
    whole = text.encode()
    start = raw.find(whole)
    if start < 0:
        return [1.0] * len(text)
    result = []
    for char in text:
        end = start + len(char.encode())
        result.append(min(each[start:end]))
        start = end
    return result


def read_stream(lines: Iterable[str]) -> Iterator[str]:
    """The pieces of text in a stream of server-sent events."""
    for line in lines:
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        choices = json.loads(line[6:]).get("choices")
        if choices and (piece := choices[0]["delta"].get("content")):
            yield piece


class LlamaServer:
    def __init__(
        self,
        model: Path,
        projector: Path | None = None,
        options: tuple[str, ...] = SMOOTH,
    ):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        command = ["llama-server", "-m", str(model), "-c", "8192", "-np", "1"]
        command += ["--host", "127.0.0.1", "--port", str(port), "--reasoning", "off"]
        if projector:
            command += ["--mmproj", str(projector), "--image-max-tokens", "4096"]
        command += options
        self._log = tempfile.TemporaryFile("w+")
        self._client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=600)
        self._process = subprocess.Popen(
            command, stdout=self._log, stderr=subprocess.STDOUT
        )
        try:
            self._wait_until_ready()
        except BaseException:
            self.close()
            raise

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                self._log.seek(0)
                raise RuntimeError(f"llama-server stopped:\n{self._log.read()[-3000:]}")
            try:
                if self._client.get("/health").status_code == 200:
                    return
            except httpx.TransportError:
                pass
            time.sleep(0.3)
        raise TimeoutError("llama-server did not become ready")

    def ask(
        self, prompt: str, image: Image.Image | None = None, schema: dict | None = None
    ) -> str:
        return self._choice(chat_payload(prompt, image, schema))["message"]["content"]

    def ask_with_certainty(
        self, prompt: str, image: Image.Image | None = None
    ) -> tuple[str, list[float]]:
        """The answer, and for each of its characters how likely the model found it.

        A character gets the likelihood of the piece of text that it came in.
        """
        choice = self._choice(chat_payload(prompt, image) | {"logprobs": True})
        text = choice["message"]["content"]
        return text, spread(text, (choice.get("logprobs") or {}).get("content") or [])

    def _choice(self, payload: dict) -> dict:
        response = self._client.post("/v1/chat/completions", json=payload)
        response.raise_for_status()
        choice = response.json()["choices"][0]
        if choice["finish_reason"] == "length":
            raise RuntimeError("answer was cut off, often a sign of endless repetition")
        return choice

    def write(self, prompt: str) -> Iterator[str]:
        """Answers in plain text, piece by piece."""
        payload = chat_payload(prompt) | {"stream": True, "max_tokens": 1200}
        with self._client.stream(
            "POST", "/v1/chat/completions", json=payload
        ) as response:
            response.raise_for_status()
            yield from read_stream(response.iter_lines())

    def close(self) -> None:
        self._client.close()
        self._process.terminate()
        try:
            self._process.wait(10)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._log.close()
