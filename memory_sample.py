"""Sample Windows Ollama working sets and total GPU memory during a benchmark."""
import csv
import io
import os
import subprocess
import threading


class MemorySample:
    def __init__(self):
        self.stop = threading.Event()
        self.peak = {"gpu_total_mib": None, "ollama_working_set_mib": None, "samples": 0}
        self.thread = threading.Thread(target=self.run, daemon=True)

    def command(self, args):
        return subprocess.check_output(args, timeout=8, text=True, errors="replace",
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)

    def run(self):
        while not self.stop.is_set():
            try:
                gpu = sum(int(x.strip()) for x in self.command([
                    "nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"
                ]).splitlines() if x.strip())
                old = self.peak["gpu_total_mib"]
                self.peak["gpu_total_mib"] = max(old or 0, gpu)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            if os.name == "nt":
                try:
                    rows = csv.reader(io.StringIO(self.command([
                        "tasklist", "/FI", "IMAGENAME eq ollama*", "/FO", "CSV", "/NH"])))
                    kib = sum(int("".join(c for c in r[4] if c.isdigit()))
                              for r in rows if len(r) >= 5 and r[0].lower().startswith("ollama"))
                    old = self.peak["ollama_working_set_mib"]
                    self.peak["ollama_working_set_mib"] = max(old or 0, round(kib / 1024, 1))
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
            self.peak["samples"] += 1
            self.stop.wait(1)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()
