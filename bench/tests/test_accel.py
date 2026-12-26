import json

from ocrbench.accel import HEADERS, run_round, summary

SAMPLE = {
    "language": "en",
    "script": "latin",
    "lines": ["a modem city"],
    "truth": "a modern city",
}


class Runtime:
    closed = False

    def __init__(self, answer):
        self.answer = answer

    def ask(self, prompt, schema):
        return self.answer

    def close(self):
        self.closed = True


def test_round_scores_answers_and_closes_runtime():
    edits = {"edits": [{"line": 0, "find": "modem", "replace": "modern"}]}
    runtime = Runtime(json.dumps(edits))
    result = run_round("good", lambda: runtime, [SAMPLE])
    assert runtime.closed
    assert result["answers"][0]["improved"] == 1
    [row] = summary([result, result])
    assert len(row) == len(HEADERS)
    assert row[:2] == ["good", "2"] and row[6:] == ["2", "0", "0", "0"]


def test_bad_answers_are_counted_not_fatal():
    result = run_round("bad", lambda: Runtime("not json"), [SAMPLE])
    assert summary([result])[0][-1] == "1"
