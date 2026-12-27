import json

from ocrllm.assistant import choose_pages, decide, phrases, schema_for


def actions(schema):
    return [o["properties"]["action"]["const"] for o in schema["anyOf"]]


def test_phrases_come_with_and_without_punctuation():
    found = phrases('replace "New York" now.')
    assert "New York" in found and "now" in found and "now." in found
    assert "" not in found


def test_selection_actions_need_a_selection():
    assert "fix_selection" not in actions(schema_for("fix this", ""))
    with_selection = schema_for("it is Berlin", "Bcrlin")
    assert "change_selection" in actions(with_selection)
    everywhere = next(
        o["properties"]
        for o in with_selection["anyOf"]
        if o["properties"]["action"]["const"] == "replace_everywhere"
    )
    assert "Bcrlin" in everywhere["find"]["enum"]
    assert "Bcrlin" not in everywhere["replace"]["enum"]


def test_a_word_is_never_replaced_by_itself():
    asked = []

    def think(prompt, schema):
        asked.append(schema)
        new = "oksin" if len(asked) == 2 else "oksın"
        plan = {"action": "replace_everywhere", "find": "oksın", "replace": new}
        return json.dumps(plan)

    plan = decide(think, "", "oksın yerine oksin", "")
    assert (plan["find"], plan["replace"]) == ("oksın", "oksin")
    choices = asked[1]["properties"]["replace"]["enum"]
    assert "oksın" not in choices and "oksin" in choices


def test_pages_for_an_answer_fit_the_space():
    pages = {n: f"page {n} " + "word " * 100 for n in range(1, 101)}
    pages[70] += "Damascus " * 5
    chosen = choose_pages(pages, "Where is Damascus mentioned?", 40, 3000)
    assert {40, 1, 70} <= set(chosen)
    assert sum(len(pages[n]) for n in chosen) <= 3000
    assert choose_pages({}, "x", 1) == []


def test_long_page_in_view_is_still_shown():
    assert choose_pages({1: "x" * 5000}, "y", 1, 1000) == [1]
