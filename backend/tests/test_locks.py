from ocrllm.locks import Lock


def test_one_holder_at_a_time(tmp_path):
    first, second = Lock(tmp_path / "x.lock"), Lock(tmp_path / "x.lock")
    assert second.is_free()
    assert first.take() and first.take()
    assert not second.is_free() and not second.take()
    first.give()
    assert second.take() and not first.is_free()
