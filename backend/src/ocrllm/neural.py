"""The chat model on Apple's Neural Engine.

It leaves the graphics chip free, so it can stay loaded without slowing anything down.
It runs in a process of its own, because its software is still new.
"""

import importlib.util
import multiprocessing
import os
import platform
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

MODEL = "gemma-e2b-ane"
CONTEXT = 4096
ANSWER_TOKENS = 900


def available() -> bool:
    """Needs an Apple chip, macOS 27 and the optional packages."""
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return False
    if int(platform.mac_ver()[0].split(".")[0]) < 27:
        return False
    names = ("litert_lm", "ai_edge_litert_sdk_apple_coreai")
    return all(importlib.util.find_spec(name) for name in names)


@contextmanager
def _tidy(folder: Path | None = None, old: float = 600):
    """Removes what loading the model leaves behind, about 1 GB each time.

    LiteRT unpacks the model into the temporary folder and never deletes it. Nothing needs
    these files once the model is loaded. Those of an earlier crash go as well.
    """
    import fcntl  # Only exists where this model does.

    folder = folder or Path(tempfile.gettempdir())
    graphs = folder / "com.apple.MetalPerformanceShadersGraph"
    # Two apps must not delete each other's files while they are loading.
    with open(folder / "ocrllm-loading.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        known = set(folder.glob("litert_coreai_*"))
        try:
            yield
        finally:
            for path in folder.glob("litert_coreai_*"):
                try:
                    stale = time.time() - path.stat().st_mtime > old
                except OSError:
                    continue
                if path not in known or stale:
                    shutil.rmtree(path, ignore_errors=True)
            for path in graphs.glob(f"mpsgraph-{os.getpid()}-*"):
                shutil.rmtree(path, ignore_errors=True)
            # Of other programs in this folder nothing is known, so only files that have
            # the names of this model's are taken for leftovers of a crash.
            for file in graphs.glob("mpsgraph-*/**/decode_*_ANE_region_*.mlir"):
                if file.exists() and time.time() - file.stat().st_mtime > old:
                    left = file.relative_to(graphs).parts[0]
                    shutil.rmtree(graphs / left, ignore_errors=True)


def _serve(pipe) -> None:
    import litert_lm as lib

    from ocrllm.ocr.models import MODELS

    lib.set_min_log_severity(lib.LogSeverity.FATAL)
    try:
        path, _ = MODELS[MODEL].fetch()
        with _tidy():
            engine = lib.Engine(
                str(path), backend=lib.Backend.NPU(), max_num_tokens=CONTEXT
            )
    except Exception as problem:
        pipe.send(("error", f"{type(problem).__name__}: {problem}"[:300]))
        return
    pipe.send(("ready", None))
    options = {
        "thinking_config": lib.ThinkingConfig(enable_thinking=False),
        "sampler_config": lib.SamplerConfig(top_k=1, temperature=0.0),
    }
    guided = lib.ConstrainedDecodingConfig(
        enable=True, provider=lib.LiteRtLmConstraintProviderType.LL_GUIDANCE
    )
    try:
        while True:
            prompt, schema = pipe.recv()
            try:
                if schema is None:
                    with engine.create_conversation(
                        max_output_tokens=ANSWER_TOKENS, **options
                    ) as talk:
                        for piece in talk.send_message_async(prompt):
                            pipe.send(("piece", str(piece.contents)))
                else:
                    with engine.create_conversation(
                        constrained_decoding_config=guided, **options
                    ) as talk:
                        answer = talk.send_message(
                            prompt, response_format=lib.ResponseFormat.json(schema)
                        )
                        pipe.send(("piece", str(answer.contents)))
                pipe.send(("end", None))
            except Exception as problem:
                pipe.send(("error", f"{type(problem).__name__}: {problem}"[:300]))
    except (EOFError, OSError, KeyboardInterrupt):
        pass


class NeuralModel:
    def __init__(self, serve=_serve):
        self._serve = serve
        self._context = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._process = None
        self._pipe = None
        self.ready = False

    def prepare(self) -> None:
        with self._lock:
            self._start()

    def _start(self) -> None:
        if self._process and self._process.is_alive():
            return
        self._pipe, other = self._context.Pipe()
        self._process = self._context.Process(
            target=self._serve, args=(other,), daemon=True
        )
        self._process.start()
        other.close()
        self._receive()
        self.ready = True

    def _receive(self) -> tuple[str, str | None]:
        try:
            kind, value = self._pipe.recv()
        except (EOFError, OSError) as problem:
            self._stop()
            raise RuntimeError("the chat model stopped unexpectedly") from problem
        if kind == "error":
            raise RuntimeError(value)
        return kind, value

    def _pieces(self, prompt: str, schema: dict | None) -> Iterator[str]:
        with self._lock:
            self._start()
            self._pipe.send((prompt, schema))
            abandoned = False
            while True:
                # An error also ends the answer, so nothing is left to read then.
                kind, value = self._receive()
                if kind == "end":
                    return
                if abandoned:
                    continue
                try:
                    yield value
                except GeneratorExit:
                    # Without this, the rest would appear in the next answer.
                    abandoned = True

    def ask(self, prompt: str, schema: dict) -> str:
        return "".join(self._pieces(prompt, schema))

    def write(self, prompt: str) -> Iterator[str]:
        return self._pieces(prompt, None)

    def _stop(self) -> None:
        self.ready = False
        if self._pipe:
            self._pipe.close()
        if self._process:
            self._process.join(3)
            if self._process.is_alive():
                self._process.kill()
        self._process = self._pipe = None

    def close(self) -> None:
        # A long answer must not hold up the end of the app.
        if self._lock.acquire(timeout=2):
            try:
                self._stop()
            finally:
                self._lock.release()
        elif self._process:
            self._process.kill()
