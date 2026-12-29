"""Exercise the HTTP bridge, local mbox, index and approval using synthetic mail."""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
from private_ai.process_util import stop_tree

root = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix="private-ai-bridge-") as temp:
    os.environ["LOCAL_AI_DATA"] = temp
    from private_ai import core
    core.init()
    token = core.secret("bridge")
    admin = core.secret("admin")
    mbox = Path(temp) / "Inbox"
    mbox.write_bytes(b"From sender Mon Jan 1 00:00:00 2024\n"
                     b"Message-ID: <test@example.invalid>\nSubject: Rechnung\n\n"
                     b"Ihr Abonnement verlaengert sich monatlich.\n")
    core.set_setting("local_mbox", {"folder": str(mbox)})
    env = {**os.environ, "LOCAL_AI_OFFLINE_GUARD": "1",
           "PYTHONPATH": str(root / "local_guard") + os.pathsep + str(root)}
    with open(Path(temp) / "server.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "private_ai.server:app",
            "--host", "127.0.0.1", "--port", "8766", "--no-access-log"],
            cwd=root, env=env, stdout=log, stderr=log)
        stop = threading.Event()
        message = {"reference": "synthetic:1", "folder_id": "folder",
                   "header_message_id": "test@example.invalid", "subject": "Rechnung",
                   "body_unavailable": True, "tags": []}

        def bridge():
            with httpx.Client(base_url="http://127.0.0.1:8766", timeout=10, trust_env=False,
                              headers={"Authorization": "Bearer " + token}) as client:
                while not stop.is_set():
                    try:
                        res = client.post("/bridge/poll", json={"instance": "synthetic"})
                        res.raise_for_status()
                        req = res.json().get("request")
                        if req:
                            op = req["operation"]
                            if op == "read_message":
                                result = dict(message)
                            elif op in ("search_messages", "scan_page"):
                                result = {"messages": [dict(message)], "cursor": None}
                            elif op == "change_tags":
                                message["tags"] = req["args"]["add"]
                                result = {"reference": message["reference"], "tags": message["tags"]}
                            else:
                                result = []
                            client.post("/bridge/reply", json={"id": req["id"], "result": result}).raise_for_status()
                    except httpx.HTTPError:
                        pass
                    stop.wait(.05)

        thread = threading.Thread(target=bridge, daemon=True)
        try:
            with httpx.Client(base_url="http://127.0.0.1:8766", timeout=20, trust_env=False) as client:
                for _ in range(120):
                    try:
                        if client.get("/").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    if proc.poll() is not None:
                        raise RuntimeError("Test server exited")
                    time.sleep(.5)
                else:
                    raise RuntimeError("Test server did not start")
                thread.start()
                login = client.post("/api/login", json={"token": admin})
                login.raise_for_status()
                client.headers["X-CSRF-Token"] = login.json()["csrf"]
                client.post("/api/index", json={"operation": "start"}).raise_for_status()
                for _ in range(100):
                    state = client.get("/api/state").json()["index"]
                    if state["status"] == "ready":
                        break
                    if state["status"] == "failed":
                        raise RuntimeError(state["error"])
                    time.sleep(.1)
                assert state["status"] == "ready"
                search = client.post("/mcp", headers={"Authorization": "Bearer " + core.secret("mcp"),
                    "Accept": "application/json, text/event-stream"}, json={
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "search_messages", "arguments": {"query": "Abonnement"}}})
                search.raise_for_status()
                assert "synthetic:1" in search.text and "snapshot_created" in search.text
                action = core.stage("change_tags", {"reference": "synthetic:1", "add": ["Invoice"]})
                assert message["tags"] == []
                client.post("/api/approve", json={"actions": [
                    {"id": action["id"], "version": action["version"]}]}).raise_for_status()
                for _ in range(100):
                    status = client.get("/api/state").json()["actions"][0]["status"]
                    if status != "executing":
                        break
                    time.sleep(.1)
                assert status == "success" and message["tags"] == ["Invoice"]
                print("Synthetic HTTP bridge, local mbox index and approved tagging passed")
        finally:
            stop.set()
            if thread.is_alive():
                thread.join(timeout=10)
            stop_tree(proc)
