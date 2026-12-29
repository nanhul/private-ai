from private_ai import core


def test_recent_turns_are_bounded_and_chronological(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    core.init()
    core.add_turn("user", "Synthetic older")
    core.add_turn("user", "Synthetic first")
    core.add_turn("assistant", "Synthetic second")
    assert [t["content"] for t in core.turns(2)] == ["Synthetic first", "Synthetic second"]
    assert [t["content"] for t in core.turns(1)] == ["Synthetic second"]
    assert core.turns(0) == []
