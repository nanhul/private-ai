"""Use Open WebUI's own deletion methods for this project's local chat store."""
import argparse
import asyncio
import os
import time
from private_ai import core

p = argparse.ArgumentParser()
g = p.add_mutually_exclusive_group(required=True)
g.add_argument("--prune", action="store_true")
g.add_argument("--clear", action="store_true")
g.add_argument("--check", action="store_true")
p.add_argument("--confirm", action="store_true")
args = p.parse_args()
if args.clear and not args.confirm:
    raise SystemExit("--clear requires --confirm")
if not (core.DATA / "webui" / "webui.db").exists():
    print("No Open WebUI database")
    raise SystemExit(0)
from start_webui import configuration
_, env = configuration()
os.environ.update(env)
from sqlalchemy import select
from open_webui.internal.db import get_async_db_context
from open_webui.models.chats import Chat, Chats


async def main():
    cutoff = int(time.time()) - int(core.setting("retention_days", 30)) * 86400
    async with get_async_db_context() as db:
        query = select(Chat.id)
        if not args.clear:
            query = query.where(Chat.updated_at < cutoff)
        ids = list((await db.execute(query)).scalars())
    if args.check:
        print("Expired Open WebUI chats:", len(ids))
        return
    failed = 0
    for chat_id in ids:
        if not await Chats.delete_chat_by_id(chat_id):
            failed += 1
    print("Open WebUI chats removed:", len(ids) - failed, "failed:", failed)
    if failed:
        raise SystemExit(1)


asyncio.run(main())
