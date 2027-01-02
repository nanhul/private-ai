import asyncio
import json

import httpx

from private_ai import core, server


class Tags:
    def raise_for_status(self):
        pass

    def json(self):
        return {"models": [{"name": "synthetic"}]}


class Client:
    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def get(self, path):
        assert path == "/api/tags"
        return Tags()


def setup_chat(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path)
    core.init()
    core.set_setting("model", "synthetic")
    monkeypatch.setattr(server.httpx, "AsyncClient", Client)

    async def list_tools():
        return []

    monkeypatch.setattr(server.mcp, "list_tools", list_tools)


def test_tool_failure_is_visible_persisted_and_available_to_followup(monkeypatch, tmp_path):
    setup_chat(monkeypatch, tmp_path)
    payloads = []

    async def model_events(client, payload):
        payloads.append(json.loads(json.dumps(payload)))
        if len(payloads) == 1:
            yield {"type": "message", "message": {"tool_calls": [
                {"function": {"name": "search_messages", "arguments": {"query": "synthetic"}}}]}}
        else:
            yield {"type": "message", "message": {"content": "Die Suche ist fehlgeschlagen."}}

    async def dispatch(name, args):
        raise TimeoutError("sensitive message content")

    monkeypatch.setattr(server, "model_events", model_events)
    monkeypatch.setattr(server, "dispatch", dispatch)

    async def run():
        first = [event async for event in server.chat_events("Synthetische Suche", "a" * 32)]
        core.set_setting("context_length", 32768)
        second = [event async for event in server.chat_events("Warum?", "a" * 32)]
        return first, second

    first, _ = asyncio.run(run())
    assert [p["options"]["num_ctx"] for p in payloads] == [16384, 16384, 32768]
    assert [e["state"] for e in first if e["type"] == "tool"] == ["running", "error"]
    assert "timeout" in payloads[1]["messages"][-1]["content"]
    assert "sensitive message content" not in str(payloads)
    turns = core.turns(conversation="a" * 32)
    assert [t["role"] for t in turns] == ["user", "assistant", "user", "assistant"]
    assert turns[1]["activity"][0]["state"] == "error"
    assert "Previous tool failures" in payloads[2]["messages"][2]["content"]


def test_context_setting_validates_and_persists(monkeypatch, tmp_path):
    import pytest

    setup_chat(monkeypatch, tmp_path)

    class Request:
        def __init__(self, value):
            self.value = value

        async def json(self):
            return {"context_length": self.value}

    asyncio.run(server.settings(Request(32768)))
    assert core.setting("context_length") == 32768
    for invalid in (True, "16384", 0, 1000000):
        with pytest.raises(ValueError, match="context length"):
            asyncio.run(server.settings(Request(invalid)))


def test_model_failure_preserves_question_and_safe_error(monkeypatch, tmp_path):
    setup_chat(monkeypatch, tmp_path)

    async def fail(client, payload):
        raise httpx.ConnectError("private path and data")
        yield  # async generator

    monkeypatch.setattr(server, "model_events", fail)

    async def run():
        return [event async for event in server.chat_events("Frage", "b" * 32)]

    events = asyncio.run(run())
    turns = core.turns(conversation="b" * 32)
    assert events[-1]["type"] == "error"
    assert [t["role"] for t in turns] == ["user", "assistant"]
    assert turns[0]["content"] == "Frage"
    assert turns[1]["content"] == events[-1]["message"]
    assert "private path" not in str(events) + str(turns)


def test_chat_rejects_nonlocal_model_endpoint_before_connecting(monkeypatch, tmp_path):
    setup_chat(monkeypatch, tmp_path)
    monkeypatch.setenv("LOCAL_AI_OLLAMA_URL", "http://example.invalid:11435")

    client_calls = []

    def forbidden_client(**kwargs):
        client_calls.append(kwargs)
        raise AssertionError("A nonlocal connection must not be attempted")

    monkeypatch.setattr(server.httpx, "AsyncClient", forbidden_client)

    async def run():
        return [event async for event in server.chat_events("Synthetische Frage", "c" * 32)]

    events = asyncio.run(run())
    assert events[-1]["type"] == "error"
    assert "example.invalid" not in str(events)
    assert client_calls == []


def test_disconnect_closes_chat_lock_and_records_interrupted_tool(monkeypatch, tmp_path):
    setup_chat(monkeypatch, tmp_path)

    async def model_events(client, payload):
        yield {"type": "message", "message": {"tool_calls": [
            {"function": {"name": "search_messages", "arguments": {"query": "synthetic"}}}]}}

    monkeypatch.setattr(server, "model_events", model_events)

    async def run():
        events = server.chat_events("Frage", "c" * 32)
        async for event in events:
            if event["type"] == "tool":
                assert event["state"] == "running"
                break
        await events.aclose()
        assert not server.chat_lock.locked()

    asyncio.run(run())
    turns = core.turns(conversation="c" * 32)
    assert [t["role"] for t in turns] == ["user", "assistant"]
    assert turns[1]["activity"][0]["state"] == "error"
    assert "unterbrochen" in turns[1]["activity"][0]["message"]
