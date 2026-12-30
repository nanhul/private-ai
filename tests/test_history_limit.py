from private_ai import core
import sqlite3
import pytest


def test_recent_turns_are_bounded_and_chronological(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    core.init()
    core.add_turn("user", "Synthetic older")
    core.add_turn("user", "Synthetic first")
    core.add_turn("assistant", "Synthetic second")
    assert [t["content"] for t in core.turns(2)] == ["Synthetic first", "Synthetic second"]
    assert [t["content"] for t in core.turns(1)] == ["Synthetic second"]
    assert core.turns(0) == []


def test_legacy_migration_and_conversation_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    with sqlite3.connect(tmp_path / "state.sqlite3") as db:
        db.execute("CREATE TABLE turns (id TEXT PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL)")
        db.execute("INSERT INTO turns VALUES ('old','user','Synthetic legacy',1)")
    core.init()
    core.init()  # Migration is idempotent.
    first, second = "a" * 32, "b" * 32
    core.add_turn("user", "Synthetic first", first)
    core.add_turn("assistant", "Synthetic reply", first)
    core.add_turn("user", "Synthetic second", second)
    assert [t["content"] for t in core.turns(conversation="legacy")] == ["Synthetic legacy"]
    assert [t["content"] for t in core.turns(1, first)] == ["Synthetic reply"]
    assert [t["content"] for t in core.turns(conversation=second)] == ["Synthetic second"]
    assert {c["id"] for c in core.conversations()} == {"legacy", first, second}
    with pytest.raises(ValueError):
        core.turns(conversation="../invalid")
