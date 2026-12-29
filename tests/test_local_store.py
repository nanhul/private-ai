from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys

from private_ai import core
from private_ai import local_store
from private_ai.bridge import Broker


def test_bridge_connection_expires(monkeypatch):
    broker = Broker()
    assert not broker.connected()
    monkeypatch.setattr("private_ai.bridge.time.monotonic", lambda: 100.0)
    broker.heartbeat()
    assert broker.connected()
    monkeypatch.setattr("private_ai.bridge.time.monotonic", lambda: 111.0)
    assert not broker.connected()


def test_read_only_mbox_and_ambiguous_ids(tmp_path):
    p = tmp_path / "Inbox"
    first = (b"From sender Mon Jan  1 00:00:00 2024\n"
             b"Message-ID: <a@example.invalid>\nSubject: Test\n\nRechnung\n")
    p.write_bytes(first)
    core.set_setting("local_mbox", {"folder": str(p)})
    assert "Rechnung" in local_store.body("folder", "a@example.invalid")
    assert p.read_bytes() == first
    p.write_bytes(first + first)
    local_store.cache.clear()
    assert local_store.body("folder", "a@example.invalid") is None
    assert local_store.body("other", "a@example.invalid") is None


def test_concurrent_approval_locks_once():
    a = core.stage("change_tags", {"reference": "demo:1", "add": ["Invoice"]})
    def attempt(_):
        try:
            core.lock_action(a["id"], a["version"])
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(8))) == 1
    core.finish(a["id"], "uncertain", {"error": "Synthetic interruption"})


def test_python_guard_rejects_external_network():
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "LOCAL_AI_OFFLINE_GUARD": "1",
           "PYTHONPATH": str(root / "local_guard")}
    code = """import socket
try:
    socket.getaddrinfo('example.invalid', 80)
except PermissionError:
    pass
else:
    raise AssertionError('external DNS allowed')
try:
    socket.socket().connect(('192.0.2.1', 80))
except PermissionError:
    pass
else:
    raise AssertionError('external socket allowed')
"""
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=15)
