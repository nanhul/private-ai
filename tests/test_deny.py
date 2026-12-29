from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from private_ai import core
from private_ai import server


def test_deny_requires_human_session_and_keeps_action_immutable():
    action = core.stage("change_tags", {"reference": "demo:1", "add": ["Invoice"]})
    payload = {"id": action["id"], "version": action["version"]}
    # These endpoints do not require the MCP lifespan. The suite's system
    # fixture owns it, since the MCP session manager cannot be restarted.
    client = TestClient(server.app, base_url="http://127.0.0.1:8765")
    try:
        assert client.post("/api/deny", json=payload).status_code == 401
        login = client.post("/api/login", json={"token": server.ADMIN})
        assert login.status_code == 200
        assert client.post("/api/deny", json=payload).status_code == 401
        headers = {"X-CSRF-Token": login.json()["csrf"]}
        assert client.post("/api/deny", headers={**headers, "Origin": "https://evil.invalid"},
                           json=payload).status_code == 403
        stale = client.post("/api/deny", headers=headers, json={**payload, "version": 2})
        assert stale.status_code == 400
        before = list(server.mail.messages[0]["tags"])
        response = client.post("/api/deny", headers=headers, json=payload)
        assert response.status_code == 200
        assert response.json()["status"] == "denied"
        assert response.json()["result"]["reason"]
        assert server.mail.messages[0]["tags"] == before
        assert client.post("/api/deny", headers=headers, json=payload).status_code == 400
        assert client.post("/api/approve", headers=headers, json={"actions": [payload]}).json()["results"][0]["error"]
        assert client.post("/api/edit", headers=headers, json={**payload, "remove": True}).status_code == 400
    finally:
        client.close()


def test_deny_and_approve_lock_cannot_both_win():
    action = core.stage("change_tags", {"reference": "demo:1", "add": ["Invoice"]})

    def attempt(fn):
        try:
            fn(action["id"], action["version"])
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (core.deny_action, core.lock_action)))
    assert sum(results) == 1
    status = core.action(action["id"])["status"]
    assert status in ("denied", "executing")
    if status == "executing":
        core.finish(action["id"], "failed", {"error": "Synthetic test cleanup"})


def test_denial_allowed_for_disabled_function_and_retained_until_cleanup():
    policies = core.policies()
    action = core.stage("change_tags", {"reference": "demo:1", "add": ["Invoice"]})
    try:
        core.set_setting("policies", {**policies, "change_tags": "disabled"})
        denied = core.deny_action(action["id"], action["version"])
        assert denied["status"] == "denied"
        with pytest.raises(ValueError):
            core.lock_action(action["id"], action["version"])
        core.cleanup(clear=True)
        with pytest.raises(KeyError):
            core.action(action["id"])
    finally:
        core.set_setting("policies", policies)
