from ocrllm.ocr.mixed import MixedEngine
from ocrllm.ocr.scripts import line_script, main_script, script_of


class Sure:
    """Stands in for PP-OCR: each model reads only its own alphabet well."""

    def __init__(self, answers):
        self.answers = answers

    def recognise(self, pieces, script):
        return [self.answers[script][int(p[0, 0])] for p in pieces]


def test_each_line_is_read_by_the_model_of_its_alphabet():
    import numpy as np

    engine = MixedEngine(arabic=None)
    engine._small = Sure(
        {
            "latin": [("Invoice", 0.99), ("aniogeia", 0.7), ("älailaig", 0.7)],
            "greek": [("Invoice", 0.99), ("αλήθεια", 0.98), ("1", 0.99)],
            "arabic": [("Invoice", 0.98), ("a", 0.4), ("كان مولده", 0.97)],
            "japanese": [("Invoice", 0.97), ("a", 0.4), ("a", 0.4)],
        }
    )
    pieces = [np.full((10, 100), i) for i in range(3)]
    assert [name for name, _, _ in engine._choose(pieces)] == ["latin", "greek", "arabic"]


def test_alphabets():
    assert script_of("ذكره في (al-Daw)") == "arabic"
    assert script_of("1490", "arabic") == "arabic"
    assert main_script(["one long English line", "αλήθεια"]) == "latin"
    # A Latin name in a vertical Japanese line still runs from top to bottom.
    assert line_script("NHK", "japanese") == "japanese"
    assert line_script("كتاب", "latin") == "arabic"
