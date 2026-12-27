import json

import anthropic
import httpx
import httpx2
import pytest
from PIL import Image

from ocrllm.remote import ClaudeModel, RemoteError, ServerModel

PICTURE = Image.new("RGB", (20, 10))


def server(handler, key="k"):
    config = {"url": "http://pc:8080", "model": "qwen", "key": key}
    return ServerModel(config, httpx.MockTransport(handler))


def test_server_gets_key_model_and_picture():
    def handler(request):
        assert request.headers["authorization"] == "Bearer k"
        body = json.loads(request.content)
        assert body["model"] == "qwen"
        assert body["messages"][0]["content"][0]["type"] == "image_url"
        message = {"message": {"content": "text"}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [message]})

    assert server(handler).ask("read", PICTURE) == "text"


def test_server_answers_piece_by_piece():
    def handler(request):
        pieces = [{"choices": [{"delta": {"content": c}}]} for c in ("a", "b")]
        body = "".join(f"data: {json.dumps(p)}\n\n" for p in pieces)
        return httpx.Response(200, text=body + "data: [DONE]\n\n")

    assert list(server(handler).write("hi")) == ["a", "b"]


def test_server_problems_are_explained():
    def offline(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(RemoteError, match="cannot be reached"):
        server(offline).models()
    with pytest.raises(RemoteError, match="key"):
        server(lambda request: httpx.Response(401)).ask("x")


def claude(answer, seen=None):
    def handler(request):
        if seen is not None:
            seen.append((request, json.loads(request.content)))
        return answer

    client = anthropic.Anthropic(
        api_key="k",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(
            transport=httpx2.MockTransport(handler)
        ),
    )
    return ClaudeModel({"key": "k", "model": "claude-opus-5-6"}, client)


def message(reason="end_turn", text="text"):
    body = {
        "id": "m",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    return httpx2.Response(200, json=body)


def test_claude_request_and_answer():
    seen = []
    schema = {"type": "object", "properties": {}, "additionalProperties": False}
    assert claude(message(), seen).ask("read", PICTURE, schema) == "text"
    _, body = seen[0]
    assert body["model"] == "claude-opus-5-6"
    assert [c["type"] for c in body["messages"][0]["content"]] == ["image", "text"]
    assert body["output_config"]["format"]["type"] == "json_schema"


def test_claude_problems_are_explained():
    with pytest.raises(RemoteError, match="declined"):
        claude(message("refusal", "")).ask("x")
    error = {"type": "error", "error": {"type": "authentication_error", "message": "x"}}
    with pytest.raises(RemoteError, match="API key"):
        claude(httpx2.Response(401, json=error)).ask("x")
    with pytest.raises(RemoteError, match="enter an API key"):
        ClaudeModel({"key": "", "model": "m"})
