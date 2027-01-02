"""Exclusive server lifetime lock for one data directory."""
import os
import sys
import time
from pathlib import Path

_lock_file = None


def lock_status(directory):
    """Distinguish a held lock from an inaccessible data directory."""
    try:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stream = (directory / "assistant.lock").open("a+b")
    except OSError:
        return "unavailable"
    with stream:
        try:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            import errno
            return "busy" if exc.errno in (errno.EACCES, errno.EAGAIN) else "unavailable"
        try:
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        except OSError:
            return "unavailable"
    return "available"


def available(directory):
    """Best-effort preflight. The server still acquires the lifetime lock."""
    return lock_status(directory) == "available"


def wait_status(directory, timeout=2):
    """Allow a previous server a short time to finish shutting down."""
    deadline = time.monotonic() + timeout
    while True:
        state = lock_status(directory)
        if state != "busy" or time.monotonic() >= deadline:
            return state
        time.sleep(min(0.2, max(0, deadline - time.monotonic())))


def acquire_server_lock(directory):
    """Keep the lock open until process exit, including on abnormal exit."""
    global _lock_file
    if _lock_file is not None:
        raise RuntimeError("The assistant server lock is already held in this process.")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "assistant.lock"
    stream = path.open("a+b")
    try:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        stream.close()
        raise RuntimeError("Another assistant may be using this data directory.") from exc
    # Never unlink the file. Other processes must lock the same file.
    _lock_file = stream


if __name__ == "__main__":
    if sys.argv[1:] != ["check"]:
        raise SystemExit("Usage: python -m private_ai.data_lock check")
    directory = os.environ.get("LOCAL_AI_DATA", Path(__file__).resolve().parents[1] / "data")
    state = wait_status(directory)
    raise SystemExit({"available": 0, "busy": 1, "unavailable": 2}[state])
