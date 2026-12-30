"""Exercise startup using disposable processes and temporary data only."""
import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

import launch
from private_ai.startup_status import StartupError, StartupStatus


def test_windows_cleanup_uses_retained_process_handle(monkeypatch):
    calls = []
    child = SimpleNamespace(poll=lambda: None, terminate=lambda: calls.append("terminate"),
                            wait=lambda timeout: calls.append(("wait", timeout)))
    monkeypatch.setattr(launch, "os", SimpleNamespace(name="nt"))
    launch.stop_supervised(child)
    assert calls == ["terminate", ("wait", 15)]


def test_windows_cleanup_skips_exited_process(monkeypatch):
    child = SimpleNamespace(poll=lambda: 0)
    monkeypatch.setattr(launch, "os", SimpleNamespace(name="nt"))
    launch.stop_supervised(child)


def test_stop_marker_cancels_wait_and_allows_cleanup(tmp_path):
    marker = tmp_path / "stop"
    supervisor = launch.Supervisor(tmp_path, tmp_path, StartupStatus(),
                                   lambda name: "absent", stop_synthetic, marker)
    child = supervisor.start("ollama", [sys.executable, "-c", "import time;time.sleep(60)"])
    try:
        marker.touch()
        with pytest.raises(KeyboardInterrupt):
            supervisor.wait("ollama")
        with pytest.raises(KeyboardInterrupt):
            supervisor.start("assistant", [sys.executable, "-c", "pass"])
    finally:
        supervisor.close()
    assert child.poll() is not None


def stop_synthetic(child):
    if child.poll() is None:
        child.terminate()
    child.wait(timeout=10)


def test_synthetic_startup_waits_through_transient_conflicts(tmp_path, monkeypatch):
    from private_ai import core, service_probe, windows_job

    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setattr(windows_job, "enable_crash_cleanup", lambda: None)
    monkeypatch.setattr(launch, "stop_supervised", stop_synthetic)
    original_start = launch.Supervisor.start
    children = []
    started = set()

    def fake_start(self, name, command, env=None):
        started.add(name)
        marker = tmp_path / (name + ".ready")
        code = ("import pathlib,time;time.sleep(.1);"
                f"pathlib.Path({str(marker)!r}).touch();time.sleep(60)")
        child = original_start(self, name, [sys.executable, "-c", code], env)
        children.append(child)
        return child

    def fake_status(name):
        if (tmp_path / (name + ".ready")).exists():
            return "ready"
        return "conflict" if name in started else "absent"

    def sleep(seconds):
        if seconds == 2:
            raise KeyboardInterrupt
        time.sleep(seconds)

    monkeypatch.setattr(launch.Supervisor, "start", fake_start)
    monkeypatch.setattr(launch, "time", SimpleNamespace(monotonic=time.monotonic, sleep=sleep))
    monkeypatch.setattr(service_probe, "status", fake_status)
    status_path = tmp_path / "status.json"
    assert launch.main(["--assistant-port", "8765", "--startup-status-file", str(status_path)]) == 0
    assert json.loads(status_path.read_text())["state"] == "ready"
    assert len(children) == 2
    assert all(child.poll() is not None for child in children)


def test_early_exit_reports_code_and_service_log(tmp_path):
    reporter = StartupStatus(tmp_path / "status.json")
    supervisor = launch.Supervisor(tmp_path, tmp_path, reporter, lambda child: stop_synthetic(child),
                                   lambda name: "absent")
    try:
        child = supervisor.start("assistant", [sys.executable, "-c", "raise SystemExit(23)"])
        child.wait(timeout=10)
        with pytest.raises(StartupError) as caught:
            supervisor.wait("assistant")
        reporter.fail(caught.value)
        status = json.loads((tmp_path / "status.json").read_text())
        assert status["state"] == "failed"
        assert status["exit_code"] == 23
        assert status["log_name"] == "assistant"
    finally:
        supervisor.close()


def test_timeout_stops_owned_process(tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "SERVICE_TIMEOUT", .05)
    reporter = StartupStatus()
    supervisor = launch.Supervisor(tmp_path, tmp_path, reporter, lambda name: "conflict",
                                   stop_synthetic)
    child = supervisor.start("ollama", [sys.executable, "-c", "import time;time.sleep(60)"])
    try:
        with pytest.raises(StartupError, match="nicht rechtzeitig"):
            supervisor.wait("ollama")
    finally:
        supervisor.close()
    assert child.poll() is not None


def test_unexpected_error_does_not_publish_exception_contents(tmp_path, monkeypatch):
    def fail(*args):
        raise RuntimeError("sensitive test value")

    monkeypatch.setattr(launch, "run", fail)
    path = tmp_path / "status.json"
    assert launch.main(["--startup-status-file", str(path)]) == 1
    contents = path.read_text()
    assert "sensitive test value" not in contents
    assert json.loads(contents)["state"] == "failed"


def test_terminal_status_is_never_recreated(tmp_path):
    path = tmp_path / "status.json"
    reporter = StartupStatus(path)
    reporter.publish("ready", state="ready")
    path.unlink()
    reporter.publish("assistant", message="late")
    assert not path.exists()


def test_status_does_not_overwrite_existing_temporary_file(tmp_path):
    path = tmp_path / "status.json"
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text("sentinel", encoding="utf-8")
    with pytest.raises(FileExistsError):
        StartupStatus(path).publish("initializing")
    assert temporary.read_text(encoding="utf-8") == "sentinel"
    assert not path.exists()
