"""Verify the paired bridge using read-only calls. Never print mail or identifiers."""
import json

import httpx
from private_ai import core


def main():
    with httpx.Client(base_url="http://127.0.0.1:8765", timeout=75, trust_env=False,
                      headers={"Authorization": "Bearer " + core.secret("mcp"),
                               "Accept": "application/json, text/event-stream"}) as client:
        def call(name, args):
            response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1,
                "method": "tools/call", "params": {"name": name, "arguments": args}})
            response.raise_for_status()
            envelope = response.json()
            result = envelope.get("result", {})
            if envelope.get("error") or result.get("isError"):
                raise RuntimeError("Read-only tool failed: " + name)
            if "structuredContent" in result:
                return result["structuredContent"]
            return json.loads(next(c["text"] for c in result["content"] if c["type"] == "text"))

        folders = call("list_folders", {})["folders"]
        tags = call("list_tags", {})["tags"]
        spam = [f for f in folders if f.get("type") in ("junk", "spam")]
        print("Folders:", len(folders), "spam folders:", len(spam), "tags:", len(tags))
        names = {str(t.get("tag", t.get("name", ""))).casefold() for t in tags}
        wanted = {"invoice", "work", "family", "friends", "newsletter", "advertisement"}
        print("Category definitions present:", len(names & wanted), "/", len(wanted))
        args = {"limit": 1, "query": ""}
        if spam:
            args["folder_id"] = spam[0]["id"]
        page = call("search_messages", args)
        messages = page.get("messages", [])
        print("Sample metadata available:", bool(messages))
        if messages:
            message = call("read_message", {"reference": messages[0]["reference"]})
            print("Local body available:", "body" in message and not message.get("body_unavailable"))
        mapped = core.setting("local_mbox", {})
        print("Mapped spam folders:", sum(f["id"] in mapped for f in spam), "/", len(spam))
        checked = available = 0
        for folder in folders:
            if folder["id"] not in mapped:
                continue
            page = call("search_messages", {"folder_id": folder["id"], "query": "", "limit": 1})
            if not page.get("messages"):
                continue
            sample = call("read_message", {"reference": page["messages"][0]["reference"]})
            checked += 1
            available += int("body" in sample and not sample.get("body_unavailable"))
            if checked >= 5:
                break
        print("Mapped local bodies available:", available, "/", checked)
        print("No changes requested.")


if __name__ == "__main__":
    main()
