"""Compare local decision precision on synthetic German email examples."""
import argparse
import json
import time
from pathlib import Path
from private_ai.decision_worker import Classifier
from tools.evaluation.category_cases import CASES, LABELS

p = argparse.ArgumentParser()
p.add_argument("--precision", choices=["fp32", "fp16", "int8"], default="int8")
p.add_argument("--model", default=str(Path(__file__).resolve().parents[2] / "data" / "decision-model"))
args = p.parse_args()
start = time.perf_counter()
model = Classifier(args.model, args.precision)
load = time.perf_counter() - start
rows = []
for text, expected in CASES:
    start = time.perf_counter()
    scores = model.classify(text, LABELS)
    actual = max(scores, key=scores.get)
    rows.append({"expected": expected, "actual": actual, "correct": actual == expected,
                 "seconds": round(time.perf_counter() - start, 3), "scores": scores})
from tools.evaluation.memory_peak import peak_working_set
print(json.dumps({"precision": args.precision, "load_seconds": round(load, 3),
                  "peak_working_set_mib": peak_working_set(),
                  "correct": sum(r["correct"] for r in rows), "total": len(rows),
                  "cases": rows}, indent=2))
