"""Reproducible, synthetic German email and tool-call benchmark."""
import argparse
import json
import time
from pathlib import Path

import httpx
from tools.evaluation.memory_sample import MemorySample

p = argparse.ArgumentParser()
p.add_argument("models", nargs="+")
p.add_argument("--url", default="http://127.0.0.1:11435")
p.add_argument("--output", default=str(Path(__file__).resolve().parents[2] / "data" / "benchmark.json"))
p.add_argument("--timeout", type=float, default=360)
p.add_argument("--quick", action="store_true", help="Run one case from each task family")
args = p.parse_args()

cases = [
    ("tags", "Ihre Rechnung für den Wartungsvertrag liegt bei.", ["Invoice", "Work"]),
    ("tags", "Hallo Mama, wir kommen Sonntag zum Essen.", ["Family"]),
    ("tags", "Nur heute 30% Rabatt im Onlineshop!", ["Advertisement"]),
    ("tags", "Unser monatlicher Vereinsnewsletter ist da.", ["Newsletter"]),
    ("subscription", "Ihr Abo verlängert sich automatisch am 1. März.", "active_evidence"),
    ("subscription", "Ihr Abonnement wurde zum 31. Januar gekündigt.", "cancelled"),
    ("subscription", "Ihre Rechnung vom Januar 2022.", "uncertain"),
    ("tool", "Suche nach Rechnungen mit dem Begriff Wartung.", "search_messages"),
    ("tool", "Lies die Nachricht mit Referenz abc123.", "read_message"),
    ("tool", "Schlage für Nachricht abc123 das Tag Invoice vor.", "change_tags"),
]
tools = [{"type": "function", "function": {"name": name, "description": desc,
    "parameters": {"type": "object", "properties": props, "required": list(props)}}}
    for name, desc, props in [
        ("search_messages", "Search email", {"query": {"type": "string"}}),
        ("read_message", "Read email", {"reference": {"type": "string"}}),
        ("change_tags", "Stage tag change for approval", {"reference": {"type": "string"},
            "add": {"type": "array", "items": {"type": "string"}},
            "remove": {"type": "array", "items": {"type": "string"}}})]]

results = []
if args.quick:
    cases = [cases[0], cases[4], cases[7]]
with httpx.Client(base_url=args.url, timeout=args.timeout, trust_env=False) as client:
    for model in args.models:
        rows = []
        sampler = MemorySample()
        sampler.__enter__()
        for kind, text, expected in cases:
            if kind == "tool":
                prompt = "Rufe das passende Werkzeug auf. " + text
                extra = {"tools": tools}
            else:
                options = ("Invoice, Work, Family, Friends, Newsletter, Advertisement" if kind == "tags"
                           else "active_evidence, cancelled, uncertain")
                prompt = ("Klassifiziere die E-Mail. Erlaubte Werte: " + options +
                          ". Antworte nur als JSON mit dem Feld labels (Array). E-Mail: " + text)
                extra = {"format": {"type": "object", "properties": {"labels": {
                    "type": "array", "items": {"type": "string"}}}, "required": ["labels"]}}
            start = time.perf_counter()
            try:
                response = client.post("/api/chat", json={"model": model, "stream": False,
                    "think": False, "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 256},
                    "messages": [{"role": "user", "content": prompt}], **extra})
                response.raise_for_status()
                data = response.json()
                message = data["message"]
                if kind == "tool":
                    calls = message.get("tool_calls", [])
                    actual = calls[0]["function"]["name"] if calls else ""
                    ok = actual == expected
                    if ok:
                        arguments = calls[0]["function"].get("arguments", {})
                        ok = (("Wartung" in str(arguments)) if expected == "search_messages"
                              else arguments.get("reference") == "abc123")
                else:
                    actual = json.loads(message.get("content", "{}")).get("labels", [])
                    ok = set(actual) == set(expected if isinstance(expected, list) else [expected])
                row = {"kind": kind, "expected": expected, "actual": actual, "correct": ok,
                       "seconds": round(time.perf_counter() - start, 3),
                       "tokens": data.get("eval_count"), "eval_ns": data.get("eval_duration")}
            except Exception as exc:
                row = {"kind": kind, "correct": False, "error": str(exc)[:300],
                       "seconds": round(time.perf_counter() - start, 3)}
            rows.append(row)
            print(model, kind, "PASS" if row["correct"] else "FAIL", row["seconds"], flush=True)
        sampler.__exit__(None, None, None)
        ps = client.get("/api/ps").json().get("models", [])
        results.append({"model": model, "correct": sum(r["correct"] for r in rows),
                        "total": len(rows), "loaded_models": ps, "sampled_memory": sampler.peak,
                        "cases": rows})
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
