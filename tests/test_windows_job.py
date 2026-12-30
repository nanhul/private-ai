"""Exercise crash cleanup using only disposable synthetic processes."""
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from private_ai import windows_job


@pytest.mark.parametrize("failure", ["create", "configure", "assign"])
def test_job_setup_failure_is_fail_closed(monkeypatch, failure):
    import ctypes

    kernel = MagicMock()
    kernel.CreateJobObjectW.return_value = 0 if failure == "create" else 17
    kernel.SetInformationJobObject.return_value = failure != "configure"
    kernel.GetCurrentProcess.return_value = 99
    kernel.AssignProcessToJobObject.return_value = failure != "assign"
    monkeypatch.setattr(windows_job, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(windows_job, "_job_handle", None)
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: kernel, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code: OSError(code, "simulated access denied"), raising=False)

    with pytest.raises(OSError, match="simulated access denied"):
        windows_job.enable_crash_cleanup()
    assert windows_job._job_handle is None
    if failure == "create":
        kernel.CloseHandle.assert_not_called()
    else:
        kernel.CloseHandle.assert_called_once_with(17)
    if failure != "assign":
        kernel.AssignProcessToJobObject.assert_not_called()


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Objects")
def test_supervisor_crash_stops_owned_descendants():
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    # The supervisor starts a child which in turn starts a grandchild.
    # Both are disposable and have no access to project data.
    child_code = (
        "import subprocess,sys,time;"
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']);"
        "print(p.pid,flush=True);time.sleep(60)"
    )
    supervisor_code = (
        "from private_ai.windows_job import enable_crash_cleanup;"
        "import subprocess,sys,time;"
        "enable_crash_cleanup();"
        f"p=subprocess.Popen([sys.executable,'-c',{child_code!r}],stdout=subprocess.PIPE,text=True);"
        "print(p.pid,p.stdout.readline().strip(),flush=True);time.sleep(60)"
    )
    supervisor = subprocess.Popen(
        [sys.executable, "-c", supervisor_code], stdout=subprocess.PIPE, text=True
    )
    handles = []
    try:
        line = supervisor.stdout.readline()
        assert line, "Synthetic supervisor exited before starting descendants"
        for pid in map(int, line.split()):
            handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            assert handle, "Could not open synthetic process"
            handles.append(handle)
        assert len(handles) == 2
        supervisor.kill()
        supervisor.wait(timeout=10)
        for handle in handles:
            assert kernel.WaitForSingleObject(handle, 10000) == 0
    finally:
        if supervisor.poll() is None:
            supervisor.kill()
        supervisor.wait(timeout=10)
        supervisor.stdout.close()
        for handle in handles:
            kernel.CloseHandle(handle)
