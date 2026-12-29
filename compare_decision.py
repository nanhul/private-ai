import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
for precision in ("int8", "fp32", "fp16"):
    result = subprocess.run([sys.executable, str(root / "decision_benchmark.py"),
                             "--precision", precision], capture_output=True, text=True)
    if result.returncode:
        print(precision, "FAILED", result.stderr[-500:])
        continue
    data = json.loads(result.stdout)
    (root / "data" / ("decision-benchmark-" + precision + ".json")).write_text(
        json.dumps(data, indent=2), encoding="utf-8")
    print(precision, str(data["correct"]) + "/" + str(data["total"]),
          "load", data["load_seconds"], "seconds",
          "mean", round(sum(r["seconds"] for r in data["cases"]) / data["total"], 3), "seconds", flush=True)
