"""Stage missing category definitions for human approval. Never executes them."""
import json

import httpx
from private_ai import core

LABELS = ["Invoice", "Work", "Family", "Friends", "Newsletter", "Advertisement"]


def main():
    with httpx.Client(base_url="http://127.0.0.1:8765", timeout=75, trust_env=False,
                      headers={"Authorization": "Bearer " + core.secret("mcp"),
                               "Accept": "application/json, text/event-stream"}) as client:
        def call(name, args):
            res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": name, "arguments": args}})
            res.raise_for_status()
            result = res.json().get("result", {})
            if not result or result.get("isError"):
                raise RuntimeError("Tool failed: " + name)
            return result.get("structuredContent") or json.loads(
                next(c["text"] for c in result["content"] if c["type"] == "text"))

        tags = call("list_tags", {})["tags"]
        existing = {str(t.get("tag", t.get("name", ""))).casefold() for t in tags}
        offset = 0
        while True:
            page = call("list_pending_actions", {"offset": offset, "limit": 100})["actions"]
            for action in page:
                if action["function"] == "create_tag":
                    existing.add(action["args"]["name"].casefold())
            if len(page) < 100:
                break
            offset += len(page)
        missing = [name for name in LABELS if name.casefold() not in existing]
        if not missing:
            print("All category definitions exist or are already pending.")
            return
        results = call("stage_batch", {"items": [
            {"function": "create_tag", "arguments": {"name": name}} for name in missing]})["results"]
        print("Staged for approval:", sum(r.get("status") == "pending" for r in results))
        print("Errors:", sum("error" in r for r in results))
        print("No changes were executed.")


if __name__ == "__main__":
    main()
