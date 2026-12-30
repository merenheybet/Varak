import os
import platform
import time
import pytest

from ocrllm.neural import NeuralModel, _tidy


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


@pytest.mark.skipif(platform.system() != "Darwin", reason="only for the Mac")
def test_loading_leaves_nothing_behind(tmp_path):
    def made(name, age=0.0):
        path = tmp_path / name
        (path / "main.aimodel").mkdir(parents=True)
        os.utime(path, (time.time() - age,) * 2)
        return path

    crashed = made("litert_coreai_old", 3600)
    other = made("litert_coreai_loading_elsewhere")
    foreign = made("something_else", 3600)
    graphs = tmp_path / "com.apple.MetalPerformanceShadersGraph"
    with pytest.raises(ValueError), _tidy(tmp_path):
        own = made("litert_coreai_new")
        graph = graphs / f"mpsgraph-{os.getpid()}-now"
        graph.mkdir(parents=True)
        (graphs / "mpsgraph-1-now").mkdir()
        for name, age in (("mpsgraph-2-crashed", 3600), ("mpsgraph-3-busy", 0)):
            (graphs / name).mkdir()
            file = graphs / name / "decode_x_0_ANE_region_0_0.bc.mlir"
            file.touch()
            os.utime(file, (time.time() - age,) * 2)
        raise ValueError
    assert not (graphs / "mpsgraph-2-crashed").exists()
    assert (graphs / "mpsgraph-3-busy").exists()
    assert not crashed.exists() and not own.exists() and not graph.exists()
    assert other.exists() and foreign.exists() and (graphs / "mpsgraph-1-now").exists()
