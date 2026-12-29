"""Compare reasoning and local NLI on identical German category examples."""
import json
import subprocess
import time
from pathlib import Path

import httpx
from tools.evaluation.category_cases import CASES, LABELS
from tools.evaluation.memory_sample import MemorySample

root = Path(__file__).resolve().parents[2]
rows = []
with MemorySample() as memory, httpx.Client(base_url="http://127.0.0.1:11435",
        timeout=360, trust_env=False) as client:
    for text, expected in CASES:
        start = time.perf_counter()
        response = client.post("/api/chat", json={
            "model": "qwen3.5:9b-q4_K_M", "stream": False, "think": False,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 128},
            "format": {"type": "object", "properties": {"label": {"type": "string",
                       "enum": LABELS}}, "required": ["label"]},
            "messages": [{"role": "user", "content": "Wähle genau eine Kategorie für diese E-Mail: "
                          + text}]})
        response.raise_for_status()
        actual = json.loads(response.json()["message"]["content"])["label"]
        rows.append({"expected": expected, "actual": actual, "correct": actual == expected,
                     "seconds": round(time.perf_counter() - start, 3)})
python = root / ".webui-venv" / "Scripts" / "python.exe"
decision = subprocess.run([str(python), "-m", "tools.evaluation.decision_benchmark", "--precision", "fp32"],
                          capture_output=True, text=True, check=True, timeout=360)
report = {"reasoning": {"model": "qwen3.5:9b-q4_K_M", "cases": rows,
          "correct": sum(r["correct"] for r in rows), "sampled_memory": memory.peak},
          "decision": json.loads(decision.stdout)}
(root / "data" / "category-comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print("Reasoning", report["reasoning"]["correct"], "/", len(rows),
      "NLI", report["decision"]["correct"], "/", report["decision"]["total"])
