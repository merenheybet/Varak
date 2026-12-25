import json

import pytest

from ocrbench.correct import Edit, apply_edits, build_prompt, parse


def test_applies_small_edit():
    lines = ["a modem city", "fine"]
    assert apply_edits(lines, [Edit(0, "modem", "modern")]) == (
        ["a modern city", "fine"],
        0,
    )


@pytest.mark.parametrize(
    "edit",
    [
        Edit(5, "modem", "modern"),  # no such line
        Edit(0, "missing", "x"),  # not in the line
        Edit(0, "e", "o"),  # occurs twice
        Edit(0, "", "x"),  # empty
        Edit(0, "modem city", "completely different words"),  # too large
        Edit(0, "a m", "α m"),  # Greek letter in Latin text
    ],
)
def test_rejects_unsafe_edit(edit):
    lines = ["a modem cite"] if edit.find == "e" else ["a modem city"]
    assert apply_edits(lines, [edit]) == (lines, 1)


def test_many_small_edits_cannot_add_up_to_a_rewrite():
    edits = [Edit(0, "abc", "xyz"), Edit(0, "def", "uvw")]
    assert apply_edits(["abc def"], edits) == (["xyz def"], 1)


def test_prompt_keeps_original_script_and_parse_reads_answer():
    assert "كتاب" in build_prompt(["كتاب"])
    answer = json.dumps({"edits": [{"line": 0, "find": "a", "replace": "b"}]})
    assert parse(answer) == [Edit(0, "a", "b")]
