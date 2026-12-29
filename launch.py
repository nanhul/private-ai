"""Supervise local services. Only stop processes started by this launcher."""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from private_ai import core
from private_ai.data_lock import available as data_available
from private_ai.desktop_guard import ensure_assistant
from private_ai.ports import assistant_port, available, suggest, validate_port
from private_ai.process_util import stop_tree
from private_ai.service_probe import status
from private_ai.windows_job import enable_crash_cleanup

p = argparse.ArgumentParser()
p.add_argument("--webui", action="store_true", help="Also start Open WebUI")
p.add_argument("--demo", action="store_true", help="Use synthetic email")
p.add_argument("--desktop", action="store_true", help="Require owned assistant for desktop startup")
p.add_argument("--assistant-port", type=validate_port, help="Loopback assistant port")
args = p.parse_args()
if not data_available(core.DATA):
    raise SystemExit("Another assistant is using this data directory, or its lock cannot be checked.")
port = args.assistant_port if args.assistant_port is not None else assistant_port()
if args.assistant_port is None and not available(port):
    os.environ["LOCAL_AI_ASSISTANT_PORT"] = str(port)
    if status("assistant") == "ready":
        raise SystemExit(f"Private AI is already running on port {port}.")
    alternate = suggest()
    if alternate is None:
        raise SystemExit("Assistant port is occupied and no alternate port is available.")
    if not sys.stdin.isatty():
        raise SystemExit(f"Assistant port {port} is occupied. Choose --assistant-port {alternate}.")
    answer = input(f"Assistant port {port} is occupied. Use {alternate}? [y/N] ")
    if answer.strip().lower() not in ("y", "yes", "j", "ja"):
        raise SystemExit("Startup cancelled.")
    port = alternate
os.environ["LOCAL_AI_ASSISTANT_PORT"] = str(port)
root = core.ROOT
logdir = core.DATA / "logs"
logdir.mkdir(parents=True, exist_ok=True)
models = core.DATA / "models"
models.mkdir(parents=True, exist_ok=True)
children, logs = [], []
flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def ready(name):
    state = status(name)
    if state == "conflict":
        raise RuntimeError(name + " port is occupied by an unexpected service")
    return state == "ready"


def start(name, command, env=None):
    log = (logdir / (name + ".log")).open("a", encoding="utf-8")
    logs.append(log)
    child = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=log,
                             creationflags=flags)
    children.append((name, child))
    return child


def wait(name):
    for _ in range(120):
        if ready(name):
            return
        if any(c.poll() is not None for n, c in children if n == name):
            raise RuntimeError(name + " exited. Check " + str(logdir))
        time.sleep(1)
    raise RuntimeError(name + " did not become ready. Check " + str(logdir))


try:
    # Establish the lifetime boundary before starting any service. On Windows,
    # the OS also closes the job if this supervisor crashes or is terminated.
    enable_crash_cleanup()
    if not ready("ollama"):
        start("ollama", ["ollama", "serve"], {**os.environ, "OLLAMA_HOST": "127.0.0.1:11435",
            "OLLAMA_NO_CLOUD": "1", "OLLAMA_MODELS": str(models)})
        wait("ollama")
    ensure_assistant(
        args.desktop, ready, start, wait,
        [sys.executable, str(root / "run.py"), "--port", str(port)] + (["--demo"] if args.demo else []),
        {**os.environ, "LOCAL_AI_OFFLINE_GUARD": "1",
         "PYTHONPATH": str(root / "local_guard") + os.pathsep + os.environ.get("PYTHONPATH", "")},
    )
    if args.webui:
        webui_ready = ready("webui")
        if webui_ready and port != 8765:
            raise RuntimeError("Existing Open WebUI cannot be verified for the selected assistant port. "
                               "Stop it in its original launcher before retrying.")
        if not webui_ready:
            import runpy
            config = runpy.run_path(str(root / "start_webui.py"))
            command, env = config["configuration"]()
            start("webui", command, env)
            wait("webui")
    print(f"Assistant: http://127.0.0.1:{port}", flush=True)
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
    try:
        for name, child in reversed(children):
            try:
                stop_tree(child)
            except (OSError, subprocess.SubprocessError) as exc:
                print("Could not stop " + name + ": " + str(exc), file=sys.stderr)
    finally:
        for log in logs:
            log.close()

