"""Read explicitly configured Thunderbird mbox files without modifying them."""
import ctypes
import os
import re
from email import policy
from email.parser import BytesHeaderParser, BytesParser
from pathlib import Path

from private_ai import core

cache = {}
MAX_MESSAGE = 16 * 1024 * 1024


def local_path(value):
    p = Path(value)
    if os.name == "nt":
        if not p.is_absolute() or not re.fullmatch(r"[A-Za-z]:", p.drive):
            raise ValueError("Use a local fixed-drive path")
        if ctypes.windll.kernel32.GetDriveTypeW(p.anchor) != 3:
            raise ValueError("Use a local fixed-drive path")
        # Reject junctions and symlinks before following them.
        current = Path(p.anchor)
        for component in p.parts[1:]:
            current /= component
            if current.lstat().st_file_attributes & 0x400:
                raise ValueError("Reparse points are not supported")
    p = p.resolve(strict=True)
    if not p.is_file():
        raise ValueError("Expected an mbox file")
    return p


def message_id(value):
    return str(value or "").strip().strip("<>").strip()


def offsets(path):
    stat = path.stat()
    stamp = (stat.st_size, stat.st_mtime_ns)
    if str(path) in cache and cache[str(path)][0] == stamp:
        return cache[str(path)][1]
    found = {}
    with path.open("rb") as f:
        start, headers, collecting = None, bytearray(), False
        while True:
            pos = f.tell()
            line = f.readline(1024 * 1024)
            if not line or line.startswith(b"From "):
                if start is not None:
                    mid = message_id(BytesHeaderParser(policy=policy.default)
                                     .parsebytes(bytes(headers)).get("Message-ID"))
                    if mid:
                        found.setdefault(mid, []).append((start, pos))
                if not line:
                    break
                start, headers, collecting = f.tell(), bytearray(), True
            elif collecting:
                if line in (b"\n", b"\r\n") or len(headers) > 256 * 1024:
                    collecting = False
                else:
                    headers.extend(line)
    cache[str(path)] = (stamp, found)
    return found


def body(folder, header_id):
    """Return None if unconfigured or ambiguous. Never query a mail provider."""
    location = core.setting("local_mbox", {}).get(folder)
    mid = message_id(header_id)
    if not location or not mid:
        return None
    try:
        path = local_path(location)
        matches = offsets(path).get(mid, [])
        if len(matches) != 1:
            return None
        start, end = matches[0]
        if end - start > MAX_MESSAGE:
            return None
        with path.open("rb") as f:
            f.seek(start)
            raw = f.read(end - start)
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        if message_id(msg.get("Message-ID")) != mid:
            return None
        part = msg.get_body(preferencelist=("plain", "html"))
        if not part:
            return None
        text = part.get_content()
        if not isinstance(text, str):
            return None
        if part.get_content_type() == "text/html":
            import html
            text = html.unescape(re.sub(r"<[^>]*>", " ", re.sub(
                r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)))
        return text[:60000]
    except (OSError, ValueError, UnicodeError):
        return None
