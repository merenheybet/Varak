"""LLM runtimes used for correction. Each answers one prompt with JSON."""

from ocrllm.ocr.llama import LlamaServer
from ocrllm.ocr.models import MODELS


class LlamaRuntime:
    def __init__(self, model: str):
        self._server = LlamaServer(*MODELS[model].fetch())

    def ask(self, prompt: str, schema: dict) -> str:
        return self._server.ask(prompt, schema=schema)

    def close(self) -> None:
        self._server.close()


class LiteRtRuntime:
    def __init__(self, model: str, backend: str):
        import litert_lm  # Optional: only installed for LiteRT runs.

        self._lib = litert_lm
        litert_lm.set_min_log_severity(litert_lm.LogSeverity.ERROR)
        path, _ = MODELS[model].fetch()
        self._engine = litert_lm.Engine(
            str(path),
            backend=getattr(litert_lm.Backend, backend)(),
            max_num_tokens=4096,
        )

    def ask(self, prompt: str, schema: dict) -> str:
        lib = self._lib
        with self._engine.create_conversation(
            constrained_decoding_config=lib.ConstrainedDecodingConfig(
                enable=True,
                provider=lib.LiteRtLmConstraintProviderType.LL_GUIDANCE,
            ),
            thinking_config=lib.ThinkingConfig(enable_thinking=False),
            sampler_config=lib.SamplerConfig(top_k=1, temperature=0.0),
        ) as conversation:
            reply = conversation.send_message(
                prompt, response_format=lib.ResponseFormat.json(schema)
            )
            return str(reply.contents)

    def close(self) -> None:
        self._engine.close()


RUNTIMES = {
    "gemma-e4b": lambda: LlamaRuntime("gemma-e4b"),
    "qwen-4b": lambda: LlamaRuntime("qwen-4b"),
    "gemma-e2b-gpu": lambda: LiteRtRuntime("gemma-e2b-litert", "GPU"),
    "gemma-e2b-ane": lambda: LiteRtRuntime("gemma-e2b-ane", "NPU"),
}
