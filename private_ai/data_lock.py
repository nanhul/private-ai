"""Exclusive server lifetime lock for one data directory."""
import os
import sys
from pathlib import Path

_lock_file = None


def available(directory):
    """Best-effort preflight. The server still acquires the lifetime lock."""
    try:
        stream = (Path(directory) / "assistant.lock").open("r+b")
    except FileNotFoundError:
        return True
    except OSError:
        return False
    with stream:
        try:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            return True
        except OSError:
            return False


def acquire_server_lock(directory):
    """Keep the lock open until process exit, including on abnormal exit."""
    global _lock_file
    if _lock_file is not None:
        raise RuntimeError("The assistant server lock is already held in this process.")
    path = Path(directory) / "assistant.lock"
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
    raise SystemExit(0 if available(directory) else 1)
