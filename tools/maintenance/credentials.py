"""Explicit local credential recovery and one-time plaintext cleanup."""
import argparse
import os

from private_ai import core

p = argparse.ArgumentParser()
g = p.add_mutually_exclusive_group(required=True)
g.add_argument("--show", action="store_true", help="Display tokens in this terminal")
g.add_argument("--migrate", action="store_true", help="Protect stored tokens and remove pairing.txt")
args = p.parse_args()
core.init()
names = ("admin", "bridge", "mcp", "webui")
values = {name: core.secret(name) for name in names}
if args.show:
    for name in names[:3]:
        print(name + ": " + values[name])
else:
    # Verify DPAPI round trips before removing the redundant plaintext file.
    from private_ai.windows_secrets import PREFIX
    for name in names:
        if not core.setting("secret:" + name).startswith(PREFIX) or core.secret(name) != values[name]:
            raise RuntimeError("Credential verification failed")
    db = core.connect()
    try:
        checkpoint = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if checkpoint[0]:
            raise RuntimeError("Database is busy. Stop the local services and retry migration.")
        db.execute("VACUUM")
        checkpoint = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if checkpoint[0] or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Database cleanup could not be verified")
    finally:
        db.close()
    pairing = core.DATA / "pairing.txt"
    if pairing.exists():
        if pairing.is_symlink() or not pairing.is_file():
            raise RuntimeError("Unexpected pairing file type")
        with pairing.open("r+b", buffering=0) as f:
            f.write(b"\0" * os.fstat(f.fileno()).st_size)
            os.fsync(f.fileno())
        pairing.unlink()
    print("Service credentials protected with Windows DPAPI. Redundant pairing file removed.")
