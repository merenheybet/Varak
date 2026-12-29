import pytest

from ocrllm.splits import keep_whole


def settle(old, new, before="", after="", scan_before=None, scan_after=None):
    def read(text):
        assert text is not None, "this line did not need to be read"
        return text

    return keep_whole(
        old, new, before, after, lambda: read(scan_before), lambda: read(scan_after)
    )


ABOVE = "für sein Begräbnis ausgegeben"
SPLIT = ABOVE + " wer-"


@pytest.mark.parametrize("hyphen", "-=\u2e17\u00ad")
def test_a_whole_word_is_not_cut_to_its_second_part(hyphen):
    old = "werden. Denn der Todesgedanke"
    scan = f"{ABOVE} wer{hyphen}"
    assert settle(old, "den. Denn der Todesgedanke", ABOVE, "", scan) == old


def test_the_rest_of_the_line_and_the_split_word_are_still_corrected():
    new = settle("werdcn. Denn dcr Tod", "den. Denn der Tod", ABOVE, "", SPLIT)
    assert new == "werden. Denn der Tod"


def test_without_a_hyphen_above_the_scan_is_right():
    assert settle("Aden Weg", "den Weg", "Er ging", "", "Er ging") == "den Weg"


def test_first_part_is_not_added_if_the_next_line_has_the_word():
    assert settle(ABOVE, SPLIT, "", "werden. Denn der") == ABOVE


def test_second_part_is_not_added_if_the_line_above_has_the_word():
    above = ABOVE + " werden."
    assert settle("Denn der Tod", "den. Denn der Tod", above, "", SPLIT) == "Denn der Tod"


def test_a_whole_word_is_not_cut_to_its_first_part():
    old = ABOVE + " werden."
    assert settle(old, SPLIT, "", "Denn der", None, "den. Denn der") == old


def test_lines_stored_as_on_the_scan_stay_split():
    assert settle("dcn. Denn", "den. Denn", SPLIT) == "den. Denn"
    assert settle(ABOVE + " wer", SPLIT, "", "den. Denn") == SPLIT


def test_a_hyphen_that_belongs_to_the_word_is_kept():
    new = settle("well-developed idea", "developed idea", "a", "", "a well-")
    assert new == "well-developed idea"


@pytest.mark.parametrize("head", ["ge-", "ge:", "ges", "ge"])
def test_a_misread_hyphen_does_not_matter(head):
    above = "seiner Hütte die alten Silbergulden mit"
    scan, below = f"{above} {head}", "gepulverter Kreide"
    assert settle(below, "pulverter Kreide", above, "", scan) == below
    part = "pulverter Kreide"
    assert settle(above, scan, "", below, None, part) == above
    assert settle(above + " gepulverter", scan, "", "Kreide", None, part) == (
        above + " gepulverter"
    )


def test_a_word_that_was_missing_is_still_added():
    assert settle("Er ging in", "Er ging in den", "", "denen er", None, "denen er") == (
        "Er ging in den"
    )
    new = settle("Haus stand", "in Haus stand", "es war darin", "", "es war darin")
    assert new == "in Haus stand"


def test_an_empty_reading_stays_empty():
    assert settle("a", "") == "" and settle("", "a") == "a"
