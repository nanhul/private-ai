"""Start the loopback-only local assistant."""
import argparse
import os
from pathlib import Path
from private_ai.ports import assistant_port, validate_port

parser = argparse.ArgumentParser()
parser.add_argument("--demo", action="store_true", help="Use synthetic mail instead of Thunderbird")
parser.add_argument("--port", type=validate_port, default=assistant_port(), help="Loopback assistant port")
args = parser.parse_args()
os.environ["LOCAL_AI_ASSISTANT_PORT"] = str(args.port)
if args.demo:
    os.environ["LOCAL_AI_DEMO"] = "1"

import uvicorn
from private_ai.server import app

print(f"Open http://127.0.0.1:{args.port}")
print("For initial setup, use python -m tools.maintenance.credentials --show in a private local terminal.")
print("Mailbox mode: " + ("synthetic" if args.demo else "Thunderbird"))
uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning")
