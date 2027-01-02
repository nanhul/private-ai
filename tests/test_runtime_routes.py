from contextlib import closing

from fastapi.testclient import TestClient

from private_ai import server


def test_runtime_status_requires_session_and_serves_assets(monkeypatch):
    from private_ai import runtime_status

    async def synthetic_status(model):
        return {"model": model, "gpu": None}

    monkeypatch.setattr(runtime_status, "runtime_status", synthetic_status)
    with closing(TestClient(server.app, base_url="http://127.0.0.1:8765")) as client:
        assert client.get("/api/runtime-status").status_code == 401
        assert client.post("/api/login", json={"token": server.ADMIN}).status_code == 200
        response = client.get("/api/runtime-status")
        assert response.status_code == 200
        assert response.json()["gpu"] is None
        page = client.get("/").text
        for asset in ("runtime-status.js", "runtime-status.css"):
            assert asset in page
            assert client.get("/" + asset).status_code == 200
