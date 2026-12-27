from ocrbench.requests import CASES, judge

EMPTY = {"action": "", "find": "", "replace": ""}


def test_judge_needs_the_right_action_and_words():
    good = {"action": "replace_everywhere", "find": "Callough", "replace": "Gallough"}
    assert judge(EMPTY | good, CASES[0])
    assert not judge(EMPTY | good | {"replace": "Galough"}, CASES[0])
    assert not judge(EMPTY | {"action": "undo"}, CASES[0])
