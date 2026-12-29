"""Explicitly requested local email snapshot index."""
import asyncio
import json
import time
from private_ai import core
from private_ai import local_store

task = None
instance = None


def init_index():
    with core.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS mail_index (
          reference TEXT PRIMARY KEY, folder TEXT, search_text TEXT, summary TEXT)""")
    # Extension references are valid only for the current browser session.
    # References belong to the extension instance. Remove the old snapshot.
    clear()


def heartbeat(value):
    global instance
    if value and instance and value != instance:
        clear()
        core.set_setting("index_state", {"status": "stale", "error": "Thunderbird restarted; rebuild the index."})
    if value:
        instance = value


def status():
    return core.setting("index_state", {"status": "empty"})


def clear():
    global task
    if task and not task.done():
        task.cancel()
    task = None
    with core.connect() as db:
        db.execute("DELETE FROM mail_index")
    core.set_setting("index_state", {"status": "empty"})


async def build(mail):
    cursor, count, skipped = None, 0, 0
    try:
        while True:
            if core.policies()["read_message"] != "auto" or core.policies()["search_messages"] != "auto":
                raise PermissionError("Indexing requires automatic read and search permissions")
            page = await mail.execute("scan_page", {"cursor": cursor})
            for message in page["messages"]:
                if message.get("body_unavailable"):
                    body = await asyncio.to_thread(local_store.body, message.get("folder_id"),
                                                   message.get("header_message_id"))
                    if body is None:
                        skipped += 1
                    else:
                        message["body"] = body
                        message["body_unavailable"] = False
            with core.connect() as db:
                for message in page["messages"]:
                    body = message.pop("body", "")
                    summary = core.dumps(message)
                    searchable = (summary + " " + body).casefold()
                    db.execute("INSERT OR REPLACE INTO mail_index VALUES (?,?,?,?)",
                               (message["reference"], message.get("folder_id"), searchable, summary))
                    count += 1
            cursor = page.get("cursor")
            core.set_setting("index_state", {"status": "building", "count": count, "skipped": skipped})
            if not cursor:
                break
        core.set_setting("index_state", {"status": "ready", "count": count,
            "skipped": skipped, "created": time.time()})
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        core.set_setting("index_state", {"status": "failed", "error": str(exc)[:300]})


def start(mail):
    global task
    clear()
    core.set_setting("index_state", {"status": "building", "count": 0})
    task = asyncio.create_task(build(mail))


def search(args):
    state = status()
    cursor = args.get("cursor")
    if state.get("status") != "ready" or (cursor and not cursor.startswith("ix:")):
        return None
    if time.time() - state.get("created", 0) > core.setting("retention_days", 30) * 86400:
        clear()
        return None
    offset = int(cursor[3:]) if cursor else 0
    if offset < 0:
        raise ValueError("Invalid index cursor")
    query = args["query"].casefold()
    with core.connect() as db:
        rows = db.execute("""SELECT summary FROM mail_index
          WHERE instr(search_text,?)>0 AND (? IS NULL OR folder=?)
          ORDER BY reference LIMIT ? OFFSET ?""",
          (query, args["folder_id"], args["folder_id"], args["limit"] + 1, offset)).fetchall()
    more = len(rows) > args["limit"]
    return {"messages": [json.loads(r[0]) for r in rows[:args["limit"]]],
            "cursor": "ix:" + str(offset + args["limit"]) if more else None,
            "snapshot_created": state["created"], "unreadable": state.get("skipped", 0)}


def expire():
    state = status()
    if state.get("created") and time.time() - state["created"] > core.setting("retention_days", 30) * 86400:
        clear()
