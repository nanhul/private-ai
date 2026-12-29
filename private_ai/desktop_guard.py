"""Fail-closed ownership checks for desktop startup on Windows."""
import os
from pathlib import Path
import subprocess
from private_ai.ports import assistant_port


def listener_owned(child):
    """Check that the listener belongs to this still-running child tree."""
    if os.name != "nt" or child.poll() is not None:
        return False
    try:
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        script = Path(__file__).resolve().parents[1] / "verify-desktop-listener.ps1"
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
             "-RootProcessId", str(child.pid), "-Port", str(assistant_port())],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=20, check=False, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0 and child.poll() is None
    except (OSError, KeyError, subprocess.SubprocessError):
        return False


def ensure_assistant(desktop, ready, start, wait, command, env, verify=listener_owned):
    """Start the assistant and verify it before desktop startup can continue."""
    if ready("assistant"):
        if desktop:
            raise RuntimeError("Cannot verify an existing assistant for desktop startup.")
        return
    child = start("assistant", command, env)
    wait("assistant")
    if desktop and not verify(child):
        raise RuntimeError("Cannot verify the assistant listener for desktop startup.")

