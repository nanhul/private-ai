"""Local policy, approval queue and persistent state. No model-facing approval API."""
import json
import os
import secrets
import sqlite3
import time
import uuid
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("LOCAL_AI_DATA", ROOT / "data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Search(Strict):
    query: str = Field(default="", max_length=500)
    folder_id: str | None = None
    limit: int = Field(default=30, ge=1, le=100)
    cursor: str | None = None
    use_index: bool = False
    sender: str | None = Field(default=None, max_length=500)
    from_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    to_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @model_validator(mode="after")
    def valid_dates(self):
        start = date.fromisoformat(self.from_date) if self.from_date else None
        end = date.fromisoformat(self.to_date) if self.to_date else None
        if start and end and start > end:
            raise ValueError("Invalid date range")
        return self


class Read(Strict):
    reference: str = Field(min_length=1, max_length=300)


class Tags(Strict):
    reference: str = Field(min_length=1, max_length=300)
    add: list[str] = Field(default_factory=list, max_length=30)
    remove: list[str] = Field(default_factory=list, max_length=30)


class Classify(Strict):
    reference: str = Field(min_length=1, max_length=300)
    labels: list[str] = Field(min_length=1, max_length=12)

class CreateTag(Strict):
    name: str = Field(min_length=1, max_length=80)
    color: str = Field(default="#808080", pattern=r"^#[0-9a-fA-F]{6}$")

SCHEMAS = {"list_folders": Strict, "search_messages": Search,
           "read_message": Read, "list_tags": Strict, "change_tags": Tags,
           "create_tag": CreateTag, "classify_message": Classify}
WRITES = {"change_tags", "create_tag"}
DEFAULTS = {name: ("approval" if name in WRITES else
                   "disabled" if name == "classify_message" else "auto") for name in SCHEMAS}


def uid():
    return uuid.uuid4().hex


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def connect():
    db = sqlite3.connect(DATA / "state.sqlite3", timeout=15, factory=ClosingConnection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA secure_delete=ON")
    return db


def init():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS actions (
          id TEXT PRIMARY KEY, function TEXT NOT NULL, args TEXT NOT NULL,
          version INTEGER NOT NULL, status TEXT NOT NULL, result TEXT,
          created REAL NOT NULL, updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS turns (
          id TEXT PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS turns_created ON turns(created);
        """)
        if "conversation" not in {row["name"] for row in db.execute("PRAGMA table_info(turns)")}:
            db.execute("ALTER TABLE turns ADD COLUMN conversation TEXT")
        if "activity" not in {row["name"] for row in db.execute("PRAGMA table_info(turns)")}:
            db.execute("ALTER TABLE turns ADD COLUMN activity TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS turns_conversation ON turns(conversation, created)")


def setting(key, default=None):
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_setting(key, value):
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, dumps(value)))


def secret(name):
    from private_ai.windows_secrets import PREFIX, protect, unprotect
    key_name = "secret:" + name
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT value FROM settings WHERE key=?", (key_name,)).fetchone()
        stored = json.loads(row[0]) if row else None
        if stored and stored.startswith(PREFIX):
            return unprotect(stored)
        value = stored or secrets.token_urlsafe(36)
        encrypted = protect(value)
        if unprotect(encrypted) != value:
            raise RuntimeError("Credential protection verification failed")
        db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key_name, dumps(encrypted)))
        return value


def policies():
    return {**DEFAULTS, **setting("policies", {})}


def validate(function, args):
    if function not in SCHEMAS:
        raise ValueError("Unknown function")
    value = SCHEMAS[function].model_validate(args).model_dump()
    if function == "create_tag" and not value["name"].strip():
        raise ValueError("Tag name cannot be blank")
    if function == "change_tags":
        if not value["add"] and not value["remove"]:
            raise ValueError("Specify tags to add or remove")
        if set(value["add"]) & set(value["remove"]):
            raise ValueError("A tag cannot be added and removed together")
    if function == "classify_message":
        if any(not label.strip() or len(label) > 80 for label in value["labels"]):
            raise ValueError("Labels must contain 1–80 characters")
        if len(set(value["labels"])) != len(value["labels"]):
            raise ValueError("Labels must be unique")
    return value


def decode(row):
    if row is None:
        raise KeyError("Action not found")
    obj = dict(row)
    obj["args"] = json.loads(obj["args"])
    obj["result"] = json.loads(obj["result"]) if obj["result"] else None
    return obj


def action(action_id):
    with connect() as db:
        return decode(db.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone())


def actions(limit=200, offset=0, status=None):
    with connect() as db:
        rows = db.execute("""SELECT * FROM actions WHERE (? IS NULL OR status=?)
            ORDER BY CASE WHEN status='pending' THEN 0 ELSE 1 END, created DESC
            LIMIT ? OFFSET ?""", (status, status, min(max(limit, 1), 1000), max(offset, 0))).fetchall()
    return [decode(r) for r in rows]


def stage(function, args):
    args = validate(function, args)
    if policies()[function] == "disabled":
        raise PermissionError("Function disabled")
    aid, now = uid(), time.time()
    with connect() as db:
        db.execute("INSERT INTO actions VALUES (?,?,?,?,?,?,?,?)",
                   (aid, function, dumps(args), 1, "pending", None, now, now))
    return action(aid)


def stage_batch(items):
    if not isinstance(items, list) or not 1 <= len(items) <= 200:
        raise ValueError("A batch must contain 1–200 actions")
    results = []
    for i, item in enumerate(items):
        try:
            a = stage(item["function"], item["arguments"])
            results.append({"index": i, "id": a["id"], "version": a["version"], "status": "pending"})
        except (ValueError, KeyError, TypeError, PermissionError) as exc:
            results.append({"index": i, "error": str(exc)[:300]})
    return results


def edit(aid, version, args=None, remove=False):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = decode(db.execute("SELECT * FROM actions WHERE id=?", (aid,)).fetchone())
        if row["status"] != "pending" or row["version"] != version:
            raise ValueError("Action is no longer at the requested pending version")
        if policies()[row["function"]] == "disabled":
            raise PermissionError("Function disabled")
        if remove:
            db.execute("DELETE FROM actions WHERE id=?", (aid,))
            return {"removed": aid}
        value = validate(row["function"], args)
        db.execute("UPDATE actions SET args=?,version=version+1,updated=? WHERE id=?",
                   (dumps(value), time.time(), aid))
    return action(aid)


def lock_action(aid, version):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = decode(db.execute("SELECT * FROM actions WHERE id=?", (aid,)).fetchone())
        if row["status"] != "pending" or row["version"] != version:
            raise ValueError("Action changed or already approved")
        if policies()[row["function"]] == "disabled":
            raise PermissionError("Function disabled")
        db.execute("UPDATE actions SET status='executing',updated=? WHERE id=?",
                   (time.time(), aid))
    return action(aid)


def deny_action(aid, version):
    """Record a human rejection without executing or deleting the pending action."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = decode(db.execute("SELECT * FROM actions WHERE id=?", (aid,)).fetchone())
        if row["status"] != "pending" or row["version"] != version:
            raise ValueError("Action is no longer at the requested pending version")
        # A disabled function can still be denied. No function is invoked here.
        db.execute("UPDATE actions SET status='denied',result=?,updated=? WHERE id=?",
                   (dumps({"reason": "Denied by user; no execution."}), time.time(), aid))
        return decode(db.execute("SELECT * FROM actions WHERE id=?", (aid,)).fetchone())


def finish(aid, status, result):
    with connect() as db:
        db.execute("UPDATE actions SET status=?,result=?,updated=? WHERE id=? AND status='executing'",
                   (status, dumps(result), time.time(), aid))


def recover():
    # Never automatically replay a write after an interrupted process.
    with connect() as db:
        db.execute("UPDATE actions SET status='uncertain',result=?,updated=? WHERE status='executing'",
                   (dumps({"error": "Server stopped during execution; check Thunderbird before retrying."}), time.time()))


def conversation_id(value):
    if value == "legacy" or isinstance(value, str) and len(value) == 32 and all(
            c in "0123456789abcdef" for c in value):
        return value
    raise ValueError("Invalid conversation")


def add_turn(role, content, conversation="legacy", activity=None):
    conversation = conversation_id(conversation)
    with connect() as db:
        db.execute("INSERT INTO turns (id,role,content,created,conversation,activity) VALUES (?,?,?,?,?,?)",
                   (uid(), role, content, time.time(), None if conversation == "legacy" else conversation,
                    dumps(activity) if activity else None))


def turn_row(row):
    result = dict(row)
    result["activity"] = json.loads(result["activity"]) if result.get("activity") else []
    return result


def turns(limit=None, conversation=None):
    where, params = "", ()
    if conversation is not None:
        conversation = conversation_id(conversation)
        where, params = (" WHERE conversation IS NULL", ()) if conversation == "legacy" else (
            " WHERE conversation=?", (conversation,))
    with connect() as db:
        if limit is None:
            return [turn_row(r) for r in db.execute("SELECT * FROM turns" + where + " ORDER BY created, rowid", params)]
        rows = db.execute("SELECT * FROM turns" + where + " ORDER BY created DESC, rowid DESC LIMIT ?",
                          (*params, max(0, int(limit)))).fetchall()
        return [turn_row(r) for r in reversed(rows)]


def conversations():
    with connect() as db:
        return [{"id": row[0] or "legacy", "updated": row[1]} for row in db.execute(
            "SELECT conversation, MAX(created) AS updated FROM turns "
            "GROUP BY conversation ORDER BY updated DESC")]


def cleanup(clear=False):
    days = max(1, min(int(setting("retention_days", 30)), 3650))
    cutoff = time.time() - days * 86400
    with connect() as db:
        if clear:
            db.execute("DELETE FROM turns")
            db.execute("DELETE FROM actions WHERE status IN ('success','failed','uncertain','denied')")
        else:
            db.execute("DELETE FROM turns WHERE created<?", (cutoff,))
            db.execute("DELETE FROM actions WHERE updated<? AND status IN ('success','failed','uncertain','denied')", (cutoff,))
