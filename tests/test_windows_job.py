"""Exercise crash cleanup using only disposable synthetic processes."""
import os
import subprocess
import sys

import pytest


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
