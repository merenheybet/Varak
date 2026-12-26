import pytest

from ocrbench.metrics import bag_error, cer, normalize, substring_distance


def test_normalize_composes_accents_and_collapses_space():
    assert normalize("U\u0308bung \n  eins", "latin") == "\u00dcbung eins"


def test_normalize_arabic_drops_vowels_stretching_and_direction_marks():
    assert normalize("\u200fكَتَـبَ", "arabic") == "كتب"


def test_normalize_arabic_ignores_edition_differences():
    printed = normalize("٥٩٣ (فاطمة) على ؛ مكة .", "arabic")
    assert printed == normalize("593 - فَاطِمَة علي، مكة", "arabic")


def test_normalize_japanese_removes_spaces_and_line_breaks():
    assert normalize("日本 語\nの", "japanese") == "日本語の"


def test_cer():
    assert cer("modem", "modern") == pytest.approx(2 / 6)


def test_empty_truth_is_an_error():
    with pytest.raises(ValueError):
        cer("a", "")


def test_bag_error_ignores_order():
    assert bag_error("two one", "one two") == 0
    assert cer("two one", "one two") > 0


def test_substring_distance_finds_line_inside_page():
    page = "the quick brown fox jumps"
    assert substring_distance("quick brown", page) == 0
    assert substring_distance("quick brovvn", page) == 2
