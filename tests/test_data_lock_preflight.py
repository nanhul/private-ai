import subprocess
import sys
from pathlib import Path

from private_ai import data_lock


def test_preflight_observes_lifetime_lock(tmp_path):
    assert data_lock.available(tmp_path)
    script = ("from private_ai.data_lock import acquire_server_lock; "
              "import sys; acquire_server_lock(sys.argv[1]); "
              "print('locked', flush=True); sys.stdin.readline()")
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen([sys.executable, "-c", script, str(tmp_path)], cwd=root,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            assert child.stdout.readline().strip() == "locked"
            assert not data_lock.available(tmp_path)
            assert data_lock.lock_status(tmp_path) == "busy"
        finally:
            child.communicate("\n", timeout=10)
    assert data_lock.available(tmp_path)


def test_unusable_directory_is_distinct_from_a_busy_lock(tmp_path):
    not_a_directory = tmp_path / "file"
    not_a_directory.write_text("synthetic", encoding="utf-8")
    assert data_lock.lock_status(not_a_directory) == "unavailable"
    assert not data_lock.available(not_a_directory)


def test_wait_retries_only_busy_locks(monkeypatch, tmp_path):
    states = iter(["busy", "busy", "available"])
    sleeps = []
    monkeypatch.setattr(data_lock, "lock_status", lambda _: next(states))
    monkeypatch.setattr(data_lock.time, "sleep", sleeps.append)
    assert data_lock.wait_status(tmp_path) == "available"
    assert len(sleeps) == 2
    monkeypatch.setattr(data_lock, "lock_status", lambda _: "unavailable")
    assert data_lock.wait_status(tmp_path) == "unavailable"
    assert len(sleeps) == 2


def test_busy_timeout_does_not_remove_lock(tmp_path):
    script = ("from private_ai.data_lock import acquire_server_lock; "
              "import sys; acquire_server_lock(sys.argv[1]); "
              "print('locked', flush=True); sys.stdin.readline()")
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen([sys.executable, "-c", script, str(tmp_path)], cwd=root,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            assert child.stdout.readline().strip() == "locked"
            assert data_lock.wait_status(tmp_path, timeout=0) == "busy"
            assert (tmp_path / "assistant.lock").exists()
        finally:
            child.communicate("\n", timeout=10)
    assert data_lock.wait_status(tmp_path, timeout=0) == "available"
