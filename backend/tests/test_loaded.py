import time

from ocrllm.assistant import Loaded


class Model:
    closed = False

    def close(self):
        self.closed = True


def test_model_loads_once_and_unloads_when_quiet():
    made = []

    def load():
        made.append(Model())
        return made[-1]

    loaded = Loaded(load, idle_seconds=0.1)
    loaded.use(lambda m: None)
    loaded.use(lambda m: None)
    assert len(made) == 1 and not made[0].closed
    time.sleep(0.4)
    assert made[0].closed
    loaded.use(lambda m: None)
    assert len(made) == 2
    loaded.close_if_quiet(60)
    assert not made[1].closed
    loaded.close_if_quiet(0)
    assert made[1].closed
