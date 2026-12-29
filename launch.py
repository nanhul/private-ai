"""Supervise local services. Only stop processes started by this launcher."""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import core
from process_util import stop_tree

p = argparse.ArgumentParser()
p.add_argument("--webui", action="store_true", help="Also start Open WebUI")
p.add_argument("--demo", action="store_true", help="Use synthetic email")
args = p.parse_args()
root = core.ROOT
logdir = core.DATA / "logs"
logdir.mkdir(parents=True, exist_ok=True)
models = core.DATA / "models"
models.mkdir(parents=True, exist_ok=True)
children, logs = [], []
flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def reachable(url, expected=None):
    try:
        with httpx.Client(timeout=2, trust_env=False) as c:
            r = c.get(url)
            return r.status_code == 200 and (not expected or expected in r.text[:2000])
    except httpx.HTTPError:
        return False


def start(name, command, env=None):
    log = (logdir / (name + ".log")).open("a", encoding="utf-8")
    logs.append(log)
    child = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=log,
                             creationflags=flags)
    children.append((name, child))


def wait(url, name, expected=None):
    for _ in range(120):
        if reachable(url, expected):
            return
        if any(c.poll() is not None for n, c in children if n == name):
            raise RuntimeError(name + " exited. Check " + str(logdir))
        time.sleep(1)
    raise RuntimeError(name + " did not become ready. Check " + str(logdir))


try:
    if not reachable("http://127.0.0.1:11435/api/version", "version"):
        start("ollama", ["ollama", "serve"], {**os.environ, "OLLAMA_HOST": "127.0.0.1:11435",
            "OLLAMA_NO_CLOUD": "1", "OLLAMA_MODELS": str(models)})
        wait("http://127.0.0.1:11435/api/version", "ollama", "version")
    if not reachable("http://127.0.0.1:8765/"):
        start("assistant", [sys.executable, str(root / "run.py")] + (["--demo"] if args.demo else []),
              {**os.environ, "LOCAL_AI_OFFLINE_GUARD": "1",
               "PYTHONPATH": str(root / "local_guard") + os.pathsep + os.environ.get("PYTHONPATH", "")})
        wait("http://127.0.0.1:8765/", "assistant")
    else:
        print("Assistant already running; its existing mailbox mode is unchanged.", flush=True)
    if args.webui:
        if not reachable("http://127.0.0.1:8088/health"):
            import runpy
            config = runpy.run_path(str(root / "start_webui.py"))
            command, env = config["configuration"]()
            start("webui", command, env)
            wait("http://127.0.0.1:8088/health", "webui")
    print("Assistant: http://127.0.0.1:8765", flush=True)
    if args.webui:
        print("Open WebUI: http://127.0.0.1:8088", flush=True)
    print("Credentials are protected with Windows DPAPI for this user.", flush=True)
    print("Press Ctrl+C to stop services started by this launcher.", flush=True)
    while True:
        time.sleep(2)
        for name, child in children:
            if child.poll() is not None:
                raise RuntimeError(name + " exited. Check " + str(logdir))
except KeyboardInterrupt:
    pass
finally:
    for name, child in reversed(children):
        stop_tree(child)
    for log in logs:
        log.close()
