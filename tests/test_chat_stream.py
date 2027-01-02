import asyncio
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from private_ai.chat_stream import model_events
from private_ai import server


class Response:
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def raise_for_status(self):
        pass

    async def aiter_lines(self):
        for chunk in self.chunks:
            yield json.dumps(chunk)


class Client:
    def __init__(self, chunks):
        self.chunks = chunks

    def stream(self, method, path, **kwargs):
        assert (method, path, kwargs["json"]["stream"]) == ("POST", "/api/chat", True)
        return Response(self.chunks)


def collect(chunks):
    async def run():
        return [event async for event in model_events(Client(chunks), {"model": "synthetic"})]
    return asyncio.run(run())


def test_stream_text_ignores_reasoning_and_assembles_tool_fragments():
    events = collect([
        {"message": {"thinking": "private reasoning", "content": "Searching"}},
        {"message": {"tool_calls": [{"function": {"index": 0, "name": "search_", "arguments": '{"query":'}}]}},
        {"message": {"tool_calls": [{"function": {"index": 0, "name": "messages", "arguments": '"test"}'}}]}},
        {"done": True},
    ])
    assert [e["type"] for e in events] == ["delta", "reset", "status", "message"]
    assert events[-1]["message"]["tool_calls"] == [
        {"function": {"name": "search_messages", "arguments": '{"query":"test"}'}}]
    assert "private reasoning" not in str(events)


def test_stream_requires_completion():
    with pytest.raises(RuntimeError, match="unterbrochen"):
        collect([{"message": {"content": "partial"}}])


def test_stream_endpoint_requires_session_and_csrf(monkeypatch):
    async def fake_events(prompt, conversation):
        yield {"type": "delta", "text": "Hallo"}
        yield {"type": "done", "message": "Hallo"}

    monkeypatch.setattr(server, "chat_events", fake_events)
    with closing(TestClient(server.app, base_url="http://127.0.0.1:8765")) as client:
        payload = {"message": "Synthetic", "conversation": "a" * 32}
        assert client.post("/api/chat/stream", json=payload).status_code == 401
        login = client.post("/api/login", json={"token": server.ADMIN})
        csrf = login.json()["csrf"]
        response = client.post("/api/chat/stream", json=payload, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200
        assert [json.loads(line)["type"] for line in response.text.splitlines()] == ["delta", "done"]
        assert client.post("/api/chat", json=payload, headers={"X-CSRF-Token": csrf}).json() == {"message": "Hallo"}


def test_markdown_script_is_served_before_app_script():
    with closing(TestClient(server.app, base_url="http://127.0.0.1:8765")) as client:
        page = client.get("/").text
        assert page.index('/markdown.js') < page.index('/app.js')
        response = client.get("/markdown.js")
        assert response.status_code == 200
        assert "javascript" in response.headers["content-type"]
        assert "function renderMarkdown" in response.text
