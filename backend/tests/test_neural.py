import pytest

from ocrllm.neural import NeuralModel


def fake_serve(pipe):
    pipe.send(("ready", None))
    try:
        while True:
            prompt, schema = pipe.recv()
            if prompt == "crash":
                return
            if prompt == "bad":
                pipe.send(("error", "bad prompt"))
                continue
            for piece in ("one ", "two ", "three"):
                pipe.send(("piece", piece))
            pipe.send(("end", None))
    except EOFError:
        pass


@pytest.fixture
def model():
    model = NeuralModel(fake_serve)
    yield model
    model.close()


def test_answers_and_errors(model):
    assert not model.ready
    assert model.ask("x", {}) == "one two three" and model.ready
    with pytest.raises(RuntimeError, match="bad prompt"):
        model.ask("bad", {})
    assert list(model.write("x")) == ["one ", "two ", "three"]


def test_an_abandoned_answer_does_not_leak_into_the_next(model):
    pieces = model.write("x")
    assert next(pieces) == "one "
    pieces.close()
    assert model.ask("x", {}) == "one two three"


def test_restarts_after_a_crash(model):
    with pytest.raises(RuntimeError, match="unexpectedly"):
        model.ask("crash", {})
    assert model.ask("x", {}) == "one two three"
