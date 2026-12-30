import os
import sys
import time
from datetime import date, timedelta

import pytest

from ocrllm.awake import Awake
from ocrllm.backup import KEEP, Backups
from ocrllm.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "a.db")


def add(store, name):
    return store.add_document(name, "file", "en", False, [0.7])


def names(store):
    return sorted(x["name"] for x in store.documents())


def test_one_copy_a_day_and_only_the_last_days(tmp_path, store):
    backups, start = Backups(tmp_path / "b", store), date(2026, 1, 1)
    assert backups.make(start) is None and backups.list() == []  # Nothing to copy yet.
    add(store, "a")
    for day in range(KEEP + 3):
        path = backups.make(start + timedelta(day))
        os.utime(path, (day, day))
    assert backups.make(start + timedelta(KEEP + 2)) is None
    found = backups.list()
    assert len(found) == KEEP and found[0]["name"] == "ocrllm-2026-01-10.db"
    assert found[0]["documents"] == 1
    assert not list((tmp_path / "b").glob("*.partial"))


def test_going_back_and_forth(tmp_path, store):
    backups = Backups(tmp_path / "b", store)
    first = add(store, "first")
    made = backups.make(date(2026, 1, 1))
    store.delete_document(first)
    add(store, "second")
    backups.restore(made.name)
    assert names(store) == ["first"]
    # What was there before can be brought back as well.
    before = next(x["name"] for x in backups.list() if "before-restore" in x["name"])
    backups.restore(before)
    assert names(store) == ["second"]
    # The store still works, and keeps working after it was opened again.
    add(store, "third")
    store.close()
    assert names(Store(tmp_path / "a.db")) == ["second", "third"]


@pytest.mark.parametrize("name", ["../a.db", "a.db", "ocrllm-2026-01-01.db", ""])
def test_only_copies_can_be_restored(tmp_path, store, name):
    with pytest.raises(FileNotFoundError):
        Backups(tmp_path / "b", store).restore(name)


@pytest.mark.skipif(sys.platform != "darwin", reason="only for the Mac")
def test_the_mac_stays_awake_only_while_reading():
    awake = Awake()
    awake.set(True)
    helper = awake._helper
    time.sleep(0.1)
    assert helper.poll() is None
    awake.set(True)
    assert awake._helper is helper
    awake.set(False)
    assert helper.poll() is not None and awake._helper is None
