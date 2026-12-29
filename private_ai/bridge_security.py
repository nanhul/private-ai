"""Authenticated, encrypted local bridge messages. No bearer-token fallback."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

WINDOW = 60
MAX_ENVELOPE = 2_000_000
HEX = re.compile(r"[0-9a-f]{32}\Z")
EPOCH = secrets.token_hex(16)
_seen = {}


def key(token, purpose):
    return hmac.digest(token.encode("utf-8"), ("private-ai-bridge-" + purpose + "-v1").encode(), "sha256")


def aad(direction, port, method, path, stamp, nonce, epoch, status=0):
    return "\n".join(map(str, ("v1", direction, port, method, path, stamp, nonce, epoch, status))).encode()


def seal(token, associated, payload):
    iv = secrets.token_bytes(12)
    ciphertext = AESGCM(key(token, "encryption")).encrypt(
        iv, json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode(), associated)
    iv_text = base64.b64encode(iv).decode()
    data = base64.b64encode(ciphertext).decode()
    mac = hmac.new(key(token, "authentication"), associated + b"\n" + (iv_text + "\n" + data).encode(),
                   hashlib.sha256).hexdigest()
    return {"iv": iv_text, "data": data, "mac": mac}


def unseal(token, associated, envelope):
    if not isinstance(envelope, dict) or set(envelope) != {"iv", "data", "mac"}:
        raise ValueError("Invalid bridge envelope")
    iv_text, data, mac = (envelope[k] for k in ("iv", "data", "mac"))
    if not all(isinstance(v, str) for v in (iv_text, data, mac)):
        raise ValueError("Invalid bridge envelope")
    expected = hmac.new(key(token, "authentication"),
                        associated + b"\n" + (iv_text + "\n" + data).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, expected):
        raise ValueError("Invalid bridge authentication")
    try:
        iv = base64.b64decode(iv_text, validate=True)
        ciphertext = base64.b64decode(data, validate=True)
        if len(iv) != 12:
            raise ValueError("Invalid IV")
        return json.loads(AESGCM(key(token, "encryption")).decrypt(iv, ciphertext, associated))
    except Exception as exc:
        raise ValueError("Invalid bridge ciphertext") from exc


def accept(token, port, method, path, headers, raw, now=None):
    """Verify before recording the nonce. Called synchronously on the server event loop."""
    now = int(time.time()) if now is None else now
    stamp = headers.get("x-bridge-time", "")
    nonce = headers.get("x-bridge-nonce", "")
    epoch = headers.get("x-bridge-epoch", "")
    if (not re.fullmatch(r"[0-9]{1,12}", stamp) or not HEX.fullmatch(nonce)
            or abs(now - int(stamp)) > WINDOW):
        raise ValueError("Invalid bridge metadata")
    if (path == "/bridge/challenge" and epoch != "-") or (path != "/bridge/challenge" and epoch != EPOCH):
        raise ValueError("Invalid bridge epoch")
    associated = aad("request", port, method, path, stamp, nonce, epoch)
    payload = unseal(token, associated, json.loads(raw))
    for old in [n for n, expiry in _seen.items() if expiry < now]:
        del _seen[old]
    if nonce in _seen or len(_seen) >= 10000:
        raise ValueError("Replayed bridge request")
    _seen[nonce] = int(stamp) + WINDOW
    return payload, (port, method, path, stamp, nonce, epoch)


def response_envelope(token, context, payload, status=200):
    port, method, path, stamp, nonce, epoch = context
    return seal(token, aad("response", port, method, path, stamp, nonce, epoch, status), payload)
