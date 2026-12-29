from fastapi.testclient import TestClient
import pytest
from private_ai import core
from private_ai import server


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app, base_url="http://127.0.0.1:8765") as client:
        yield client


def login(client):
    response = client.post("/api/login", json={"token": server.ADMIN})
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf"]}


def test_approval_and_boundaries(client):
    if True:
        assert client.get("/api/state").status_code == 401
        assert client.post("/api/login", json={"token": "wrong"}).status_code == 401
        headers = login(client)
        assert client.post("/api/approve", json={"actions": []}).status_code == 401
        assert client.post("/api/settings", headers={**headers, "Origin": "https://evil.invalid"},
                           json={"model": "x"}).status_code == 403
        a = core.stage("change_tags", {"reference": "demo:1", "add": ["Invoice"], "remove": []})
        assert server.mail.messages[0]["tags"] == []
        edited = core.edit(a["id"], a["version"], {"reference": "demo:1", "add": ["Work"], "remove": []})
        assert client.post("/api/approve", headers=headers,
                           json={"actions": [{"id": a["id"], "version": a["version"]}]}).json()["results"][0]["error"]
        response = client.post("/api/approve", headers=headers,
                               json={"actions": [{"id": a["id"], "version": edited["version"]}]})
        assert response.status_code == 200
        assert core.action(a["id"])["status"] == "success"
        assert server.mail.messages[0]["tags"] == ["Work"]
        try:
            core.edit(a["id"], edited["version"], remove=True)
            assert False, "Executed actions must be immutable"
        except ValueError:
            pass
        replay = client.post("/api/approve", headers=headers,
                             json={"actions": [{"id": a["id"], "version": edited["version"]}]})
        assert replay.json()["results"][0]["error"]


def test_disabled_and_batch_failure(client):
    if True:
        headers = login(client)
        policies = core.policies()
        disabled = {**policies, "list_tags": "disabled"}
        assert client.post("/api/settings", headers=headers, json={"policies": disabled}).status_code == 200
        try:
            core.stage("list_tags", {})
            assert False
        except PermissionError:
            pass
        bad = core.stage("change_tags", {"reference": "missing", "add": ["Invoice"]})
        good = core.stage("change_tags", {"reference": "demo:2", "add": ["Family"]})
        client.post("/api/approve", headers=headers, json={"actions": [
            {"id": a["id"], "version": a["version"]} for a in (bad, good)]})
        assert core.action(bad["id"])["status"] == "failed"
        assert core.action(good["id"])["status"] == "success"
        core.set_setting("policies", policies)


def test_mcp_transport(client):
    if True:
        assert client.post("/mcp", json={}).status_code == 401
        headers = {"Authorization": "Bearer " + server.MCP,
                   "Accept": "application/json, text/event-stream",
                   "Content-Type": "application/json"}
        init = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1,
            "method": "initialize", "params": {"protocolVersion": "2025-03-26",
            "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
        assert init.status_code == 200, init.text
        listed = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2,
                                                               "method": "tools/list"})
        assert listed.status_code == 200, listed.text
        assert "change_tags" in listed.text
        result = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 3,
            "method": "tools/call", "params": {"name": "search_messages",
                                                "arguments": {"query": "Abo"}}})
        assert result.status_code == 200, result.text
        assert "Rechnung" in result.text


def test_retention_and_history():
    core.add_turn("user", "synthetic")
    core.cleanup(clear=True)
    assert not core.turns()


def test_agent_cannot_approve_or_change_permissions(client):
    headers = {"Authorization": "Bearer " + server.MCP,
               "Accept": "application/json, text/event-stream"}
    for name in ("approve", "settings", "execute", "lock_action"):
        response = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 9,
            "method": "tools/call", "params": {"name": name, "arguments": {}}})
        assert response.status_code == 200
        assert "error" in response.json() or response.json().get("result", {}).get("isError")
    assert client.post("/api/settings", headers=headers, json={"policies": {}}).status_code == 401
    assert client.post("/api/approve", headers=headers, json={"actions": []}).status_code == 401


def test_preview_resolves_exact_pending_action(client):
    headers = login(client)
    action = core.stage("change_tags", {"reference": "demo:1", "add": ["Invoice"], "remove": []})
    response = client.post("/api/preview", headers=headers,
        json={"id": action["id"], "version": action["version"]})
    assert response.status_code == 200
    preview = response.json()
    assert preview["subject"] == "Rechnung Abo"
    assert preview["add"] == ["Invoice"] and preview["tags_known"]
    assert "body" not in preview
    assert client.post("/api/preview", json={"id": action["id"], "version": 1}).status_code == 401
    core.edit(action["id"], action["version"], remove=True)
