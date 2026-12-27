import json

import httpx
import pytest
from PIL import Image

from ocrllm.remote import RemoteError, ServerModel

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


def cloud(handler):
    config = {"url": "https://cloud", "model": "big", "key": "k", "kind": "cloud"}
    return ServerModel(config, httpx.MockTransport(handler))


def reply(text):
    message = {"message": {"content": text}, "finish_reason": "stop"}
    return httpx.Response(200, json={"choices": [message]})


def test_cloud_gets_no_special_options():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return reply("text")

    assert cloud(handler).ask("read", PICTURE) == "text"
    assert "chat_template_kwargs" not in seen[0] and seen[0]["model"] == "big"


def test_cloud_that_turns_down_options_still_works():
    def handler(request):
        body = json.loads(request.content)
        if "temperature" in body or "response_format" in body:
            return httpx.Response(400)
        return reply('Sure: {"action": "undo"} Anything else?')

    answer = cloud(handler).ask("x", schema={"type": "object"})
    assert json.loads(answer) == {"action": "undo"}


def test_cloud_answers_piece_by_piece_without_special_options():
    def handler(request):
        assert "temperature" not in json.loads(request.content)
        piece = {"choices": [{"delta": {"content": "a"}}]}
        return httpx.Response(200, text=f"data: {json.dumps(piece)}\n\n")

    assert list(cloud(handler).write("hi")) == ["a"]


def test_cloud_problems_are_explained():
    with pytest.raises(RemoteError, match="credit"):
        cloud(lambda request: httpx.Response(402)).ask("x")
    with pytest.raises(RemoteError, match="limit"):
        cloud(lambda request: httpx.Response(429)).ask("x")
