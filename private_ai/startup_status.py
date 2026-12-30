"""Publish bounded, non-sensitive startup information to the desktop launcher."""
import json
import os
import time
from pathlib import Path


class StartupError(RuntimeError):
    """A message safe to display in the launcher."""

    def __init__(self, message, stage=None, exit_code=None, log_name=None):
        super().__init__(message)
        self.stage = stage
        self.exit_code = exit_code
        self.log_name = log_name


class StartupStatus:
    def __init__(self, path=None, clock=time.monotonic):
        self.path = Path(path) if path else None
        self.clock = clock
        self.stage = "initializing"
        self.started = clock()
        self.finished = False

    def publish(self, stage=None, state="starting", message="", timeout_seconds=None,
                exit_code=None, log_name=None):
        """Replace the status file atomically so the UI never reads partial JSON."""
        if self.finished:
            return
        if stage and stage != self.stage:
            self.stage = stage
            self.started = self.clock()
        data = {
            "stage": self.stage, "state": state, "message": message,
            "elapsed_seconds": max(0, int(self.clock() - self.started)),
            "timeout_seconds": timeout_seconds, "exit_code": exit_code, "log_name": log_name,
        }
        if self.path:
            temporary = self.path.with_name(self.path.name + f".{os.getpid()}.tmp")
            created = False
            try:
                # Do not follow an existing file or link at the temporary path.
                with temporary.open("x", encoding="utf-8") as stream:
                    created = True
                    json.dump(data, stream)
                # Windows readers may briefly hold the destination open.
                for attempt in range(10):
                    try:
                        os.replace(temporary, self.path)
                        break
                    except PermissionError:
                        if attempt == 9:
                            raise
                        time.sleep(.05)
            finally:
                if created:
                    temporary.unlink(missing_ok=True)
        if state in ("ready", "failed"):
            self.finished = True

    def fail(self, error):
        self.publish(error.stage, "failed", str(error), exit_code=error.exit_code,
                     log_name=error.log_name)
