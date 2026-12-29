"""Needs the environment of the server: env/bin/python -m pytest test_ocr_server.py"""

import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import ocr_server
import pytest
import torch
from transformers import GPT2Config, GPT2LMHeadModel, StoppingCriteriaList


class Echo:
    """Stands in for a model."""

    def answer(self, request):
        text = request["messages"][0]["content"]
        return {"message": {"content": text}, "finish_reason": "stop"}

    def stream(self, request):
        yield from ("a", "b")


class Echoes:
    repos = {"echo": ("x/echo", False)}
    lock = threading.Lock()

    def get(self, name):
        return Echo()


@pytest.fixture
def ask():
    ocr_server.Handler.models = Echoes()
    ocr_server.Handler.key = "right"
    server = ThreadingHTTPServer(("127.0.0.1", 0), ocr_server.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def send(method, path, body=None, key="right"):
        connection = http.client.HTTPConnection(*server.server_address, timeout=5)
        data = body if isinstance(body, str) else json.dumps(body) if body else None
        connection.request(method, path, data, {"Authorization": f"Bearer {key}"})
        answer = connection.getresponse()
        return answer.status, answer.read().decode()

    yield send
    server.shutdown()
    server.server_close()


CHAT = "/v1/chat/completions"
HELLO = {"messages": [{"role": "user", "content": "hello"}]}


def test_key_is_needed(ask):
    assert ask("GET", "/v1/models", key="wrong")[0] == 401
    assert ask("POST", CHAT, HELLO, key="")[0] == 401
    status, body = ask("GET", "/v1/models")
    assert status == 200 and json.loads(body)["data"][0]["id"] == "echo"


def test_answers_whole_or_piece_by_piece(ask):
    status, body = ask("POST", CHAT, HELLO)
    assert status == 200
    assert json.loads(body)["choices"][0]["message"]["content"] == "hello"
    _, body = ask("POST", CHAT, HELLO | {"stream": True})
    assert body.count("data: ") == 3 and body.endswith("data: [DONE]\n\n")


def test_bad_requests_do_not_stop_the_server(ask):
    assert ask("POST", CHAT, "no json")[0] == 400
    assert ask("POST", CHAT, {"messages": []})[0] in (400, 500)
    assert ask("POST", CHAT)[0] == 413
    assert ask("GET", "/etc/passwd")[0] == 404
    assert ask("POST", CHAT, HELLO)[0] == 200


def test_pictures_only_from_the_request():
    for url in ("http://10.0.0.1/a.png", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            ocr_server.picture(url)


def test_tokens_become_bytes():
    assert ocr_server.as_bytes("Ġab") == list(b" ab")
    assert bytes(ocr_server.as_bytes("Ùħ")) == "م".encode()


def test_likelihood_of_the_chosen_token():
    certainty = ocr_server.Certainty()
    scores = torch.tensor([[0.0, float("-inf"), 0.0]])
    assert certainty(None, scores) is scores
    assert certainty.values[0].exp().item() == pytest.approx(0.5)


def test_clock_does_not_change_the_answer():
    config = GPT2Config(n_layer=1, n_head=1, n_embd=8, vocab_size=20, eos_token_id=None)
    model = GPT2LMHeadModel(config).eval()
    clock, start = ocr_server.Clock(), torch.tensor([[1, 2]])
    options = {"max_new_tokens": 5, "do_sample": False, "pad_token_id": 0}
    plain = model.generate(start, **options)
    timed = model.generate(start, stopping_criteria=StoppingCriteriaList([clock]), **options)
    assert torch.equal(plain, timed) and "(5 tokens" in str(clock)
