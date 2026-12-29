"""End-to-end local smoke test using only synthetic mail and the real Ollama model."""
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

root = Path(__file__).resolve().parents[2]
os.environ["LOCAL_AI_DATA"] = str(root / "data" / ("smoke-" + uuid.uuid4().hex))
os.environ["LOCAL_AI_DEMO"] = "1"
from private_ai import core
import httpx
from private_ai.process_util import stop_tree

core.init()
admin = core.secret("admin")
log = (core.DATA / "server.log").open("w", encoding="utf-8")
proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "private_ai.server:app",
                         "--host", "127.0.0.1", "--port", "8766", "--no-access-log"],
                        cwd=root, stdout=log, stderr=log)
try:
    with httpx.Client(base_url="http://127.0.0.1:8766", timeout=600, trust_env=False) as client:
        for _ in range(120):
            try:
                if client.get("/").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            if proc.poll() is not None:
                raise RuntimeError("Smoke server exited")
            time.sleep(1)
        else:
            raise RuntimeError("Smoke server did not start")
        login = client.post("/api/login", json={"token": admin})
        login.raise_for_status()
        client.headers["X-CSRF-Token"] = login.json()["csrf"]
        reply = client.post("/api/chat", json={"message":
            "Suche die E-Mail mit Rechnung Abo. Lies sie und schlage für sie das Tag Invoice vor. "
            "Benutze dazu die Werkzeuge. Genehmige nichts."})
        reply.raise_for_status()
        state = client.get("/api/state").json()
        print("Chat returned:", bool(reply.json().get("message")))
        print("Pending actions:", sum(a["status"] == "pending" for a in state["actions"]))
        if not any(a["status"] == "pending" and a["function"] == "change_tags" for a in state["actions"]):
            raise RuntimeError("Model did not stage the requested tag change")
        a = next(a for a in state["actions"] if a["status"] == "pending")
        result = client.post("/api/approve", json={"actions": [{"id": a["id"], "version": a["version"]}]})
        result.raise_for_status()
        for _ in range(100):
            state = client.get("/api/state").json()
            status = next(x["status"] for x in state["actions"] if x["id"] == a["id"])
            if status != "executing":
                break
            time.sleep(.1)
        print("Approved action:", status)
        if status != "success":
            raise RuntimeError("Approved action did not succeed")
finally:
    stop_tree(proc)
    log.close()
