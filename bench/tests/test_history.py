import pytest

from ocrbench.history import append, compare, read


def record(version, cer, seconds, test_set="t1", machine="M4"):
    row = {"language": "ar", "kind": "print", "engine": "ppocr5"}
    row |= {"cer": cer, "seconds": seconds, "test_set": test_set}
    return {"version": version, "machine": machine, "rows": [row]}


def test_records_are_kept_in_order_and_versions_are_unique(tmp_path):
    path = tmp_path / "history.jsonl"
    append(path, record("v1", 0.2, 4))
    append(path, record("v2", 0.1, 3))
    assert [r["version"] for r in read(path)] == ["v1", "v2"]
    with pytest.raises(ValueError):
        append(path, record("v1", 0.2, 4))


def test_compare_shows_change():
    accuracy, speed = compare(record("v1", 0.2, 4), record("v2", 0.15, 3))
    assert accuracy[-3:] == ["20.0%", "15.0%", "-5.0 points"]
    assert speed[-3:] == ["4.0", "3.0", "-25%"]


def test_unfair_comparisons_are_refused():
    new = record("v2", 0.1, 3, test_set="t2", machine="other")
    accuracy, speed = compare(record("v1", 0.2, 4), new)
    assert accuracy[-1].startswith("not comparable")
    assert speed[-1].startswith("not comparable")
