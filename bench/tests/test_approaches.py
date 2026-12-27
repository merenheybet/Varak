from ocrbench import approaches


class Page:
    id, language, kind, script = "a", "en", "print", "latin"

    @staticmethod
    def truth_text():
        return "one two three"


def test_answers_that_leave_text_out_are_not_taken():
    assert approaches.accept("one twc three", "one  two three") == "one two three"
    assert approaches.accept("one twc three", "one two") == "one twc three"
    assert approaches.accept("one", "one " * 20) == "one"


def test_lost_and_added_text():
    assert approaches.lost_and_added("one three", "one two three", "latin") == (4 / 13, 0)


def test_summary_counts_the_best_approach():
    texts = {"ocr": "one twc three", "text": "one two three", "scan": "one two three"}
    texts["llm"] = "one three"
    result = {k: {"lines": [v], "seconds": 1.0} for k, v in texts.items()}
    rows = {r["approach"]: r for r in approaches.summary([Page()], {"a": result})}
    assert [rows[k]["best"] for k in approaches.NAMES] == [0, 1, 1, 0]
    assert rows["llm"]["lost"] == 4 / 13 and rows["ocr"]["cer"] == 1 / 13
