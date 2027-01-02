import asyncio

from private_ai import core, server


def test_search_cannot_match_bodies_without_automatic_read(monkeypatch):
    calls = []

    class Mail:
        async def execute(self, name, args):
            calls.append(args)
            return {"messages": [], "cursor": None}

    monkeypatch.setattr(server, "mail", Mail())
    monkeypatch.setattr(server.indexer, "search", lambda _: (_ for _ in ()).throw(AssertionError("index used")))
    for policy in ("disabled", "approval"):
        monkeypatch.setattr(core, "policies", lambda: {"read_message": policy, "search_messages": "auto"})
        asyncio.run(server.execute("search_messages", {"query": "synthetic", "use_index": True}))
        assert calls[-1]["metadata_only"] is True
