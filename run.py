"""Start the loopback-only local assistant."""
import argparse
import os
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--demo", action="store_true", help="Use synthetic mail instead of Thunderbird")
args = parser.parse_args()
if args.demo:
    os.environ["LOCAL_AI_DEMO"] = "1"

from private_ai import core
import uvicorn

core.init()
for name in ("admin", "bridge", "mcp"):
    core.secret(name)
print("Open http://127.0.0.1:8765")
print("For initial setup, use python -m tools.maintenance.credentials --show in a private local terminal.")
print("Mailbox mode: " + ("synthetic" if args.demo else "Thunderbird"))
uvicorn.run("private_ai.server:app", host="127.0.0.1", port=8765, access_log=False, log_level="warning")
