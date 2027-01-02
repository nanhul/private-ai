import json
import time

import pytest

from private_ai import core, indexer


@pytest.fixture
def index(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path)
    core.init()
    indexer.init_index()
    messages = [
        {"reference": "aaa", "folder_id": "inbox", "author": "Alice <alice@example.invalid>",
         "date": "2025-01-01T10:00:00Z"},
        {"reference": "zzz", "folder_id": "inbox", "author": "Alice <alice@example.invalid>",
         "date": "2027-01-02T10:00:00Z"},
        {"reference": "bbb", "folder_id": "junk", "author": "Bob <bob@example.invalid>",
         "date": "2026-01-01T10:00:00Z"},
    ]
    with core.connect() as db:
        for m in messages:
            db.execute("INSERT INTO mail_index (reference,folder,search_text,summary,message_date) "
                       "VALUES (?,?,?,?,?)", (m["reference"], m["folder_id"], m["author"].casefold(),
                                              json.dumps(m), indexer.date_timestamp(m["date"])))
    core.set_setting("index_state", {"status": "ready", "created": time.time(), "count": 3})
    return {"query": "", "folder_id": None, "limit": 1, "cursor": None, "use_index": True}


def test_index_is_opt_in_and_sorted_by_date_with_stable_cursor(index):
    assert indexer.search({**index, "use_index": False}) is None
    page = indexer.search(index)
    refs = []
    while True:
        refs.extend(m["reference"] for m in page["messages"])
        if not page["cursor"]:
            break
        page = indexer.search({**index, "cursor": page["cursor"]})
    assert refs == ["zzz", "bbb", "aaa"]
    assert indexer.search({**index, "query": "alice", "folder_id": "inbox"})["messages"][0]["reference"] == "zzz"


def test_index_cursor_expires_if_snapshot_removed(index):
    cursor = indexer.search(index)["cursor"]
    indexer.clear()
    with pytest.raises(ValueError, match="expired"):
        indexer.search({**index, "cursor": cursor})


def test_date_normalization():
    assert indexer.date_timestamp("2027-01-02T10:00:00Z") == indexer.date_timestamp("2027-01-02T11:00:00+01:00")
    assert indexer.date_timestamp(1_800_000_000_000) == 1_800_000_000
    assert indexer.date_timestamp("invalid") is None


def test_index_sender_and_inclusive_date_filters(index):
    args = {**index, "sender": "ALICE@example.invalid", "from_date": "2025-01-01",
            "to_date": "2027-01-02", "limit": 10}
    assert [m["reference"] for m in indexer.search(args)["messages"]] == ["zzz", "aaa"]
    assert [m["reference"] for m in indexer.search({**args, "from_date": "2027-01-02"})["messages"]] == ["zzz"]
    assert not indexer.search({**args, "sender": "nobody@example.invalid"})["messages"]


def test_search_date_validation():
    assert not core.Search().use_index
    assert core.Search(from_date="2027-01-02", to_date="2027-01-02").from_date == "2027-01-02"
    for args in ({"from_date": "2027-02-31"}, {"from_date": "2027-01-03", "to_date": "2027-01-02"}):
        with pytest.raises(ValueError):
            core.Search(**args)
