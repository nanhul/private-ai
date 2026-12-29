"""Manage the optional isolated CPU classifier process."""
import asyncio
import json
import os
from pathlib import Path
from private_ai import core

process = None
configuration = None
lock = asyncio.Lock()


async def close():
    global process
    if process and process.returncode is None:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 10)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
    process = None


async def classify(text, labels):
    global process, configuration
    python = Path(os.environ.get("LOCAL_AI_DECISION_PYTHON",
                  core.ROOT / ".webui-venv" / "Scripts" / "python.exe"))
    model = core.DATA / "decision-model"
    precision = core.setting("decision_precision", "fp32")
    if not python.exists() or not (model / "config.json").exists():
        raise ValueError("Optional decision model is not installed")
    async with lock:
        config = (str(python), str(model), precision)
        if process and (process.returncode is not None or configuration != config):
            if process.returncode is None:
                process.terminate()
                await process.wait()
            process = None
        if not process:
            process = await asyncio.create_subprocess_exec(
                str(python), str(Path(__file__).with_name("decision_worker.py")), str(model), precision,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env={**os.environ, "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"})
            configuration = config
        try:
            process.stdin.write((json.dumps({"text": text, "labels": labels}) + "\n").encode())
            await process.stdin.drain()
            line = await asyncio.wait_for(process.stdout.readline(), 180)
            if not line:
                raise ValueError("Decision worker exited. Check the local model and dependencies.")
            result = json.loads(line)
        except Exception:
            if process and process.returncode is None:
                process.kill()
                await process.wait()
            process = None
            raise
        if "error" in result:
            raise ValueError(result["error"])
        return result["scores"]
