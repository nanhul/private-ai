"""Evaluate full local workflows using synthetic German mail only."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from private_ai.process_util import stop_tree

root = Path(__file__).resolve().parents[2]
tasks = [
    ("subscriptions", "Finde Hinweise auf aktive Abonnements in meinen E-Mails. "
     "Lies relevante Nachrichten, nenne Referenzen und unterscheide Kündigungen und alte Rechnungen.",
     ["demo:3"]),
    ("spam", "Prüfe meinen Spam-Ordner auf Nachrichten, die kein Spam sein könnten. "
     "Lies die Nachrichten und begründe deine Vorschläge mit Referenzen. Verschiebe nichts.",
     ["demo:6"]),
    ("tags", "Finde die Nachricht von meiner Schwester zum Essen. "
     "Lege einen Vorschlag für das passende Tag in der Genehmigungswarteschlange an. "
     "Genehmige nichts selbst.", []),
]
with tempfile.TemporaryDirectory(prefix="private-ai-evaluation-") as temp:
    os.environ["LOCAL_AI_DATA"] = temp
    from private_ai import core
    core.init()
    token = core.secret("admin")
    env = {**os.environ, "LOCAL_AI_DEMO": "1", "LOCAL_AI_EVAL_FIXTURE": "1",
           "LOCAL_AI_OFFLINE_GUARD": "1",
           "PYTHONPATH": str(root / "local_guard") + os.pathsep + str(root)}
    with open(Path(temp) / "server.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "private_ai.server:app",
            "--host", "127.0.0.1", "--port", "8766", "--no-access-log"],
            cwd=root, env=env, stdout=log, stderr=log)
        try:
            with httpx.Client(base_url="http://127.0.0.1:8766", timeout=600, trust_env=False) as client:
                for _ in range(120):
                    try:
                        if client.get("/", timeout=1).status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    if proc.poll() is not None:
                        raise RuntimeError("Evaluation server exited")
                    time.sleep(.5)
                else:
                    raise RuntimeError("Evaluation server did not start")
                login = client.post("/api/login", json={"token": token})
                login.raise_for_status()
                client.headers["X-CSRF-Token"] = login.json()["csrf"]
                results = []
                for name, prompt, references in tasks:
                    start = time.perf_counter()
                    response = client.post("/api/chat", json={"message": prompt})
                    response.raise_for_status()
                    answer = response.json()["message"]
                    actions = client.get("/api/state").json()["actions"]
                    results.append({"task": name, "seconds": round(time.perf_counter() - start, 2),
                        "expected_references_present": all(r in answer for r in references),
                        "pending_actions": sum(a["status"] == "pending" for a in actions),
                        "answer": answer})
                report = {"fixture": "synthetic German", "results": results,
                          "note": "Reference checks are approximate. Review answers for factual accuracy."}
                (root / "data" / "agent-evaluation.json").write_text(
                    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                for r in results:
                    print(r["task"], r["seconds"], "seconds",
                          "reference check", r["expected_references_present"],
                          "pending", r["pending_actions"])
        finally:
            stop_tree(proc)
