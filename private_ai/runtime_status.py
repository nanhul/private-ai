"""Best-effort local runtime metrics. Missing readings remain unknown."""
import asyncio
import csv
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

_generation = None
_gpu_cache = None
_gpu_checked = 0.0


def positive_int(value):
    return value if type(value) is int and value > 0 else None


def record_generation(model, chunk):
    """Keep counters only, never prompts or generated text."""
    global _generation
    if not chunk.get("done"):
        return
    prompt = chunk.get("prompt_eval_count")
    count = positive_int(chunk.get("eval_count"))
    duration = positive_int(chunk.get("eval_duration"))
    _generation = {"model": model, "at": time.monotonic(),
                   "prompt_tokens": prompt if type(prompt) is int and prompt >= 0 else None,
                   "output_tokens": count, "tokens_per_second": round(count * 1e9 / duration, 1)
                   if count and duration else None}


def parse_gpu_csv(output):
    """Parse nvidia-smi CSV without relying on localized column headings."""
    devices = []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        if len(row) != 4:
            continue
        name, load, used, total = (value.strip() for value in row)
        def number(value):
            try:
                result = int(value)
                return result if result >= 0 else None
            except ValueError:
                return None
        load, used, total = number(load), number(used), number(total)
        if load is not None and load > 100:
            load = None
        if total == 0:
            total = None
        if used is not None and total is not None and used > total:
            used = None
        devices.append({"name": name[:100], "load_percent": load, "used_mib": used, "total_mib": total})
    return devices


def gpu_executable():
    """Use driver installation locations, avoiding executable search in the project."""
    if os.name == "nt":
        roots = [(os.environ.get("SystemRoot"), "System32/nvidia-smi.exe"),
                 (os.environ.get("ProgramFiles"), "NVIDIA Corporation/NVSMI/nvidia-smi.exe")]
        candidates = [Path(root) / suffix for root, suffix in roots if root and Path(root).is_absolute()]
    else:
        candidates = [Path("/usr/bin/nvidia-smi")]
    return next((str(path) for path in candidates if path.is_file()), None)


def gpu_status():
    global _gpu_cache, _gpu_checked
    now = time.monotonic()
    if _gpu_cache is not None and now - _gpu_checked < 5:
        return _gpu_cache
    devices = []
    executable = gpu_executable()
    if executable:
        try:
            result = subprocess.run([executable, "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                                     "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                    timeout=2, check=False,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if result.returncode == 0:
                devices = parse_gpu_csv(result.stdout)
        except (OSError, subprocess.SubprocessError, UnicodeError):
            pass
    _gpu_cache, _gpu_checked = devices, time.monotonic()
    return devices


def local_ollama_url():
    url = os.environ.get("LOCAL_AI_OLLAMA_URL", "http://127.0.0.1:11435")
    try:
        parts = urlsplit(url)
        if (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "::1") and
                not parts.username and not parts.password and parts.path in ("", "/") and
                not parts.query and not parts.fragment and parts.port is not None):
            return url
    except ValueError:
        pass
    return None


async def model_context(model):
    url = local_ollama_url()
    if not url:
        return None
    try:
        async with httpx.AsyncClient(base_url=url, timeout=2, trust_env=False) as client:
            response = await client.get("/api/ps")
            response.raise_for_status()
            models = response.json().get("models", [])
            for entry in models:
                if entry.get("name") == model or entry.get("model") == model:
                    return positive_int(entry.get("context_length"))
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    return None


async def runtime_status(model):
    devices, context = await asyncio.gather(asyncio.to_thread(gpu_status), model_context(model))
    generation = _generation if _generation and _generation["model"] == model else {}
    prompt, output = generation.get("prompt_tokens"), generation.get("output_tokens")
    headroom = max(0, context - prompt - output) if context and prompt is not None and output else None
    return {"gpus": devices, "context_length": context, "estimated_headroom": headroom,
            "tokens_per_second": generation.get("tokens_per_second"),
            "last_generation_seconds_ago": max(0, int(time.monotonic() - generation["at"]))
            if generation else None}
