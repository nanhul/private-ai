"""Request broker for the local Thunderbird extension; optional synthetic fixture."""
import asyncio
import os
import time
from private_ai import core


class Broker:
    def __init__(self):
        self.pending = {}
        self.last_seen = None

    def heartbeat(self):
        self.last_seen = time.monotonic()

    def connected(self):
        return self.last_seen is not None and time.monotonic() - self.last_seen < 10

    async def call(self, operation, args):
        rid = core.uid()
        future = asyncio.get_running_loop().create_future()
        self.pending[rid] = {"operation": operation, "args": args,
                             "future": future, "delivered": False}
        try:
            return await asyncio.wait_for(future, timeout=180 if operation == "scan_page" else 60)
        finally:
            self.pending.pop(rid, None)

    def poll(self):
        for rid, item in self.pending.items():
            if not item["delivered"] and not item["future"].done():
                item["delivered"] = True
                return {"id": rid, "operation": item["operation"], "args": item["args"]}
        return None

    def reply(self, rid, result=None, error=None):
        item = self.pending.get(rid)
        if not item or item["future"].done() or not item["delivered"]:
            raise ValueError("Request expired or unknown")
        if error:
            item["future"].set_exception(RuntimeError(str(error)[:500]))
        else:
            item["future"].set_result(result)

    async def execute(self, name, args):
        return await self.call(name, args)


class Demo:
    """Synthetic mailbox for offline testing. Never reads a mail profile."""
    def __init__(self):
        self.messages = [
            {"reference": "demo:1", "folder_id": "inbox", "subject": "Rechnung Abo",
             "author": "service@example.invalid", "body": "Ihr Monatsabo verlängert sich am 1. Januar.",
             "tags": []},
            {"reference": "demo:2", "folder_id": "spam", "subject": "Projektbesprechung",
             "author": "colleague@example.invalid", "body": "Anbei die Einladung zur Arbeitssitzung.",
             "tags": []},
        ]
        self.tags = ["Invoice", "Work", "Family", "Friends", "Newsletter", "Advertisement"]
        if os.environ.get("LOCAL_AI_EVAL_FIXTURE") == "1":
            self.messages.extend([
                {"reference": "demo:3", "folder_id": "inbox", "subject": "Ihr Musikabo verlängert sich",
                 "author": "musik@example.invalid", "body": "Ihr Monatsabo verlängert sich automatisch am 1. März.",
                 "tags": []},
                {"reference": "demo:4", "folder_id": "inbox", "subject": "Kündigung bestätigt",
                 "author": "video@example.invalid", "body": "Ihr Video-Abonnement wurde zum 31. Januar gekündigt.",
                 "tags": []},
                {"reference": "demo:5", "folder_id": "inbox", "subject": "Rechnung 2022",
                 "author": "alt@example.invalid", "body": "Rechnung für das Jahr 2022. Keine weiteren Angaben.",
                 "tags": []},
                {"reference": "demo:6", "folder_id": "spam", "subject": "Projekttermin morgen",
                 "author": "kollegin@example.invalid", "body": "Bitte kommen Sie zur Projektbesprechung um 10 Uhr.",
                 "tags": []},
                {"reference": "demo:7", "folder_id": "spam", "subject": "Gewinn sofort abholen",
                 "author": "offer@example.invalid", "body": "Sie haben einen Preis gewonnen. Klicken Sie jetzt.",
                 "tags": []},
                {"reference": "demo:8", "folder_id": "inbox", "subject": "Sonntag bei uns",
                 "author": "schwester@example.invalid", "body": "Kommt ihr Sonntag zum Essen? Liebe Grüße, Anna.",
                 "tags": []},
            ])

    async def execute(self, name, args):
        if name == "list_folders":
            return [{"id": "inbox", "name": "Inbox"}, {"id": "spam", "name": "Spam"}]
        if name == "list_tags":
            return [{"key": t, "name": t} for t in self.tags]
        if name == "create_tag":
            tag = args["name"].strip()
            if any(t.casefold() == tag.casefold() for t in self.tags):
                raise ValueError("A tag with this name already exists")
            self.tags.append(tag)
            return {"key": tag, "name": tag, "color": args["color"]}
        if name == "search_messages":
            q = args["query"].casefold()
            rows = [m for m in self.messages if
                    (not args["folder_id"] or m["folder_id"] == args["folder_id"]) and
                    q in (m["subject"] + " " + ("" if args.get("metadata_only") else m["body"]) + " " + m["author"]).casefold()]
            offset = int(args["cursor"] or "0")
            page = rows[offset:offset + args["limit"]]
            return {"messages": [{k: v for k, v in m.items() if k != "body"} for m in page],
                    "cursor": str(offset + len(page)) if offset + len(page) < len(rows) else None}
        m = next((m for m in self.messages if m["reference"] == args["reference"]), None)
        if not m:
            raise ValueError("Message reference not found")
        if name == "read_message":
            return dict(m)
        if name == "change_tags":
            if not set(args["add"] + args["remove"]) <= set(self.tags):
                raise ValueError("Unknown tag")
            m["tags"] = sorted((set(m["tags"]) | set(args["add"])) - set(args["remove"]))
            return {"reference": m["reference"], "tags": m["tags"]}
        raise ValueError("Unknown operation")
