"""Explicitly download requested models to the configured local Ollama server."""
import argparse
import httpx

p = argparse.ArgumentParser()
p.add_argument("models", nargs="+")
p.add_argument("--url", default="http://127.0.0.1:11435")
args = p.parse_args()
with httpx.Client(base_url=args.url, timeout=None, trust_env=False) as client:
    for model in args.models:
        if "cloud" in model.lower():
            raise SystemExit("Cloud model names are not allowed")
        print("Downloading", model, flush=True)
        response = client.post("/api/pull", json={"model": model, "stream": False})
        response.raise_for_status()
        if response.json().get("status") != "success":
            raise RuntimeError(response.text[:300])
        print("Ready", model, flush=True)
