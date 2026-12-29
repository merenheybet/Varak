"""Runs the models of OCRLLM on another computer. One file, nothing to install globally.

    python3 -m venv env
    env/bin/pip install -r requirements.txt
    env/bin/python ocr_server.py

It prints the address and the key to enter in the app, under Settings, "Your own
computer". It speaks the part of the OpenAI API that the app uses, like llama-server.
"""

import argparse
import base64
import gc
import hmac
import io
import json
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import torch
from huggingface_hub import snapshot_download
from PIL import Image
from transformers import (
    AutoModelForImageTextToText,
    AutoProcessor,
    BitsAndBytesConfig,
    LogitsProcessor,
    LogitsProcessorList,
    StoppingCriteria,
    StoppingCriteriaList,
    TextIteratorStreamer,
)

try:
    import xgrammar
except ImportError:
    xgrammar = None

ARABIC = "SalahALHaismawi/Nuqta-Arabic-OCR-0.8B"
LARGEST_REQUEST = 40_000_000  # Bytes. A page is sent as a PNG of a few million.
GIGABYTE = 1024**3


def device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"


def usual_model() -> tuple[str, bool]:
    """The best general model for this computer, and whether to pack it into 4 bits."""
    if device() != "cuda":
        return "Qwen/Qwen3.5-2B", False
    memory = torch.cuda.get_device_properties(0).total_memory / GIGABYTE
    if memory > 13:
        return "Qwen/Qwen3.5-4B", False
    return ("Qwen/Qwen3.5-4B" if memory > 5.5 else "Qwen/Qwen3.5-2B"), True


def _letters() -> dict[str, int]:
    """How these tokenizers write each byte as a visible letter, reversed."""
    kept = [*range(33, 127), *range(161, 173), *range(174, 256)]
    others = [byte for byte in range(256) if byte not in kept]
    return {chr(b): b for b in kept} | {chr(256 + i): b for i, b in enumerate(others)}


BYTES = _letters()


class Certainty(LogitsProcessor):
    """Notes how likely each chosen token was. The likeliest one is always chosen."""

    def __init__(self):
        self.values: list[torch.Tensor] = []

    def __call__(self, input_ids, scores):
        self.values.append(torch.log_softmax(scores.float(), dim=-1).max())
        return scores


class Format(LogitsProcessor):
    """Allows only tokens that lead to an answer in the wanted format."""

    def __init__(self, compiled, size: int):
        self._matcher = xgrammar.GrammarMatcher(compiled)
        self._mask = xgrammar.allocate_token_bitmask(1, size)
        self._started = False

    def __call__(self, input_ids, scores):
        if self._started and not self._matcher.is_terminated():
            self._matcher.accept_token(input_ids[0, -1].item())
        self._started = True
        if self._matcher.is_terminated():
            return scores
        self._matcher.fill_next_token_bitmask(self._mask)
        # 32 tokens share one number of the mask, one bit each.
        bits = self._mask[0].to(scores.device)
        places = torch.arange(scores.shape[-1], device=scores.device)
        allowed = (bits[places // 32] >> (places % 32)) & 1
        return scores.masked_fill(allowed == 0, float("-inf"))


class Stop(StoppingCriteria):
    """Ends an answer that nobody waits for any more."""

    def __init__(self):
        self.now = False

    def __call__(self, input_ids, scores, **_):
        return torch.full((input_ids.shape[0],), self.now, device=input_ids.device)


class Clock(StoppingCriteria):
    """Measures how long taking in the page takes, and then writing the text."""

    def __init__(self):
        self._start = time.perf_counter()
        self._first = self._last = 0.0
        self._count = 0

    def __call__(self, input_ids, scores, **_):
        self._last = time.perf_counter()
        self._first = self._first or self._last
        self._count += 1
        return torch.zeros(input_ids.shape[0], dtype=torch.bool, device=input_ids.device)

    def __str__(self) -> str:
        writing = self._last - self._first
        speed = (self._count - 1) / writing if writing else 0.0
        return (
            f"taking it in {self._first - self._start:.1f}s, writing {writing:.1f}s"
            f" ({self._count} tokens, {speed:.0f} per second)"
        )


class Model:
    def __init__(self, repo: str, packed: bool, folder: str | None):
        print(f"Loading {repo}", flush=True)
        options = {}
        if packed:
            options["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.bfloat16,
                # The part that looks at the picture is small and suffers from packing.
                llm_int8_skip_modules=["visual", "lm_head"],
            )
        kind = torch.float32 if device() == "cpu" else torch.bfloat16
        self._processor = AutoProcessor.from_pretrained(repo, cache_dir=folder)
        self._model = AutoModelForImageTextToText.from_pretrained(
            repo, dtype=kind, device_map=device(), cache_dir=folder, **options
        ).eval()
        self._tokenizer = self._processor.tokenizer
        self._size = self._model.get_output_embeddings().weight.shape[0]
        self._grammars = None
        if xgrammar:
            info = xgrammar.TokenizerInfo.from_huggingface(
                self._tokenizer, vocab_size=self._size
            )
            self._grammars = xgrammar.GrammarCompiler(info)

    def _inputs(self, messages: list[dict], schema: dict | None):
        images, converted = [], []
        for message in messages:
            content = message["content"]
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            parts = []
            for part in content:
                if part["type"] == "image_url":
                    images.append(picture(part["image_url"]["url"]))
                    parts.append({"type": "image"})
                else:
                    parts.append({"type": "text", "text": part["text"]})
            converted.append({"role": message["role"], "content": parts})
        if schema and not self._grammars:
            hint = f"\n\nAnswer only with JSON in this format: {json.dumps(schema)}"
            converted[-1]["content"].append({"type": "text", "text": hint})
        text = self._processor.apply_chat_template(
            converted, tokenize=False, add_generation_prompt=True, enable_thinking=False
        )
        inputs = self._processor(text=[text], images=images or None, return_tensors="pt")
        return inputs.to(self._model.device)

    def answer(self, request: dict, streamer=None, stop: Stop | None = None) -> dict:
        wanted = request.get("response_format") or {}
        schema = (wanted.get("json_schema") or {}).get("schema")
        inputs = self._inputs(request["messages"], schema)
        limit = int(request.get("max_tokens") or 4096)
        steps = LogitsProcessorList()
        if schema and self._grammars:
            compiled = self._grammars.compile_json_schema(json.dumps(schema))
            steps.append(Format(compiled, self._size))
        certainty = Certainty()
        if request.get("logprobs"):
            steps.append(certainty)
        clock = Clock()
        with torch.inference_mode():
            output = self._model.generate(
                **inputs,
                max_new_tokens=limit,
                do_sample=False,
                logits_processor=steps,
                stopping_criteria=StoppingCriteriaList([clock, *([stop] if stop else [])]),
                streamer=streamer,
            )
        print(clock, flush=True)
        chosen = output[0, inputs["input_ids"].shape[1] :].tolist()
        special = set(self._tokenizer.all_special_ids)
        complete = bool(chosen) and chosen[-1] in special
        text = self._tokenizer.decode(chosen, skip_special_tokens=True)
        if schema and not self._grammars:
            text = text[text.find("{") : text.rfind("}") + 1]
        result = {
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": "stop" if complete else "length",
        }
        if request.get("logprobs"):
            values = torch.stack(certainty.values).tolist() if certainty.values else []
            pieces = self._tokenizer.convert_ids_to_tokens(chosen)
            result["logprobs"] = {
                "content": [
                    {"token": piece, "bytes": as_bytes(piece), "logprob": value}
                    for token, piece, value in zip(chosen, pieces, values)
                    if token not in special
                ]
            }
        return result

    def stream(self, request: dict):
        """Yields the answer piece by piece."""
        streamer = TextIteratorStreamer(
            self._tokenizer, skip_prompt=True, skip_special_tokens=True, timeout=600
        )
        stop = Stop()
        problems: list[Exception] = []

        def work():
            try:
                self.answer(request, streamer, stop)
            except Exception as problem:
                problems.append(problem)
                streamer.end()

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        try:
            yield from streamer
        finally:
            stop.now = True
            thread.join()
        if problems:
            raise problems[0]


def as_bytes(piece: str) -> list[int]:
    if all(letter in BYTES for letter in piece):
        return [BYTES[letter] for letter in piece]
    return list(piece.encode())


def picture(url: str) -> Image.Image:
    # Only pictures inside the request. The server never fetches anything by itself.
    found = re.fullmatch(r"data:image/[a-z]+;base64,(.*)", url, re.DOTALL)
    if not found:
        raise ValueError("pictures have to be sent as data")
    return Image.open(io.BytesIO(base64.b64decode(found[1]))).convert("RGB")


class Models:
    """Loads models when they are needed, and makes room if memory is short."""

    def __init__(self, repos: dict[str, tuple[str, bool]], folder: str | None):
        self.repos = repos
        self._folder = folder
        self._loaded: dict[str, Model] = {}
        self.lock = threading.Lock()

    def get(self, name: str | None) -> Model:
        # Without a name, or with an unknown one, the general model answers.
        name = name if name in self.repos else next(iter(self.repos))
        if name not in self._loaded:
            if self._loaded and not self._room():
                self._loaded.clear()
                gc.collect()
                if device() == "cuda":
                    torch.cuda.empty_cache()
            self._loaded[name] = Model(*self.repos[name], self._folder)
        return self._loaded[name]

    @staticmethod
    def _room() -> bool:
        # Next to the model itself, reading a page takes about two gigabytes.
        return device() == "cuda" and torch.cuda.mem_get_info()[0] > 5 * GIGABYTE


class Handler(BaseHTTPRequestHandler):
    models: Models
    key: str
    timeout = 60

    def _allowed(self) -> bool:
        sent = self.headers.get("Authorization", "").encode()
        if hmac.compare_digest(sent, f"Bearer {self.key}".encode()):
            return True
        self._json(401, {"error": {"message": "wrong key"}})
        return False

    def _json(self, status: int, data: dict) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._json(200, {"status": "ok"})
        elif self.path == "/v1/models":
            if self._allowed():
                names = [{"id": name, "object": "model"} for name in self.models.repos]
                self._json(200, {"object": "list", "data": names})
        else:
            self._json(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:
        if self.path != "/v1/chat/completions":
            return self._json(404, {"error": {"message": "not found"}})
        if not self._allowed():
            return None
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= LARGEST_REQUEST:
                return self._json(413, {"error": {"message": "too large"}})
            request = json.loads(self.rfile.read(length))
            start = time.perf_counter()
            # One request at a time. The graphics card has no room for more.
            with self.models.lock:
                model = self.models.get(request.get("model"))
                if request.get("stream"):
                    self._stream(model, request)
                else:
                    choice = model.answer(request)
                    self._json(200, {"object": "chat.completion", "choices": [choice]})
            print(f"answered in {time.perf_counter() - start:.1f}s", flush=True)
        except (BrokenPipeError, ConnectionResetError):
            print("the app did not wait for the answer", flush=True)
        except (KeyError, ValueError, TypeError) as problem:
            self._json(400, {"error": {"message": f"{type(problem).__name__}: {problem}"}})
        except torch.OutOfMemoryError:
            torch.cuda.empty_cache()
            print("out of graphics memory. Try --general Qwen/Qwen3.5-2B", flush=True)
            self._json(507, {"error": {"message": "out of memory"}})
        except Exception as problem:
            print(f"{type(problem).__name__}: {problem}", flush=True)
            self._json(500, {"error": {"message": str(problem)}})

    def _stream(self, model: Model, request: dict) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        for piece in model.stream(request):
            data = {"choices": [{"index": 0, "delta": {"content": piece}}]}
            self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *_) -> None:
        """Requests are not logged, as they are about private pages."""


def own_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            # Sends nothing. It only shows which network the computer would use.
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", default="0.0.0.0", help="127.0.0.1 for an SSH tunnel")
    parser.add_argument("--key", help="default: a new one at every start")
    parser.add_argument("--general", help="another model for everything but Arabic")
    parser.add_argument("--no-arabic", action="store_true", help="leave out Nuqta")
    parser.add_argument("--no-packing", action="store_true", help="never use 4 bits")
    parser.add_argument("--folder", help="where to keep the downloaded models")
    choice = parser.parse_args()

    repo, packed = usual_model()
    packed = packed and not choice.no_packing
    repo = choice.general or repo
    repos = {repo.split("/")[-1].lower(): (repo, packed)}
    if not choice.no_arabic:
        repos[ARABIC.split("/")[-1].lower()] = (ARABIC, False)
    if not xgrammar:
        print("xgrammar is missing, so chat requests may be misunderstood more often.")

    Handler.models = Models(repos, choice.folder)
    Handler.key = choice.key or secrets.token_urlsafe(18)
    server = ThreadingHTTPServer((choice.host, choice.port), Handler)
    server.daemon_threads = True
    local = choice.host in ("127.0.0.1", "localhost")
    shown = "127.0.0.1" if local else own_address()
    print(f"Uses: {device()}, models: {', '.join(repos)}")
    print(f"Address: http://{shown}:{choice.port}")
    print(f"Key:     {Handler.key}")
    # Downloaded and loaded now, so that a problem shows at the start and not at the
    # first page, and the app does not have to wait for a download.
    for repo, _ in repos.values():
        print(f"Fetching {repo}, unless it is here already.", flush=True)
        snapshot_download(repo, cache_dir=choice.folder)
    with Handler.models.lock:
        Handler.models.get(None)
    print("Ready. Stop with Ctrl+C.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
