from ocrbench.evaluate import correction_stats, flag_stats, score_page

TRUTH = "a modern city\nwith old walls"


def line(text, confidence=0.99):
    return {"text": text, "confidence": confidence, "polygon": None}


def test_score_page_joins_lines():
    lines = [line("a modern city"), line("with old walls")]
    assert score_page(lines, TRUTH, "latin") == {"cer": 0, "bag_error": 0}


def test_confident_mistake_is_missed_without_second_engine():
    lines = [line("a modem city"), line("with old walls", 0.5)]
    assert flag_stats(lines, TRUTH, "latin", 0.9, None) == {
        "wrong": 1,
        "wrong_missed": 1,
        "right": 1,
        "right_flagged": 1,
    }


def test_second_engine_catches_confident_mistake():
    stats = flag_stats([line("a modem city")], TRUTH, "latin", 0.9, TRUTH)
    assert stats["wrong_missed"] == 0


def test_correction_counts_improved_and_damaged_lines():
    before = ["a modem city", "with old walls"]
    after = ["a modern city", "with cold walls"]
    assert correction_stats(before, after, TRUTH, "latin") == {
        "improved": 1,
        "damaged": 1,
        "changed": 2,
    }
