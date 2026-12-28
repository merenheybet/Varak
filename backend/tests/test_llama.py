import math

import pytest

from ocrllm.ocr.llama import spread


def piece(data, likely):
    return {"token": "?", "bytes": list(data), "logprob": math.log(likely)}


def test_certainty_reaches_every_character():
    omega = "ώ".encode()
    pieces = [piece(b"ab", 0.9), piece(omega[:1], 0.5), piece(omega[1:], 0.8)]
    assert spread("abώ", pieces) == pytest.approx([0.9, 0.9, 0.5])


def test_unclear_match_marks_nothing():
    assert spread("abc", [piece(b"xyz", 0.1)]) == [1.0, 1.0, 1.0]
    assert spread("abc", []) == [1.0, 1.0, 1.0]
