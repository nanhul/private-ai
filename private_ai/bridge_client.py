"""Local bridge protocol client used by the synthetic integration smoke test."""
import secrets
import time

from private_ai import bridge_security as security
from private_ai.ports import validate_port


def prepare(token, port, path, epoch, payload):
    port = validate_port(port)
    stamp = str(int(time.time()))
    nonce = secrets.token_hex(16)
    context = (port, "POST", path, stamp, nonce, epoch)
    headers = {"x-bridge-time": stamp, "x-bridge-nonce": nonce, "x-bridge-epoch": epoch}
    envelope = security.seal(token, security.aad("request", *context), payload)
    return headers, envelope, context


def request(client, token, port, path, epoch, payload):
    headers, envelope, context = prepare(token, port, path, epoch, payload)
    response = client.post(path, headers=headers, json=envelope, follow_redirects=False)
    response.raise_for_status()
    return security.unseal(token, security.aad("response", *context, response.status_code), response.json())


def challenge(client, token, port):
    return request(client, token, port, "/bridge/challenge", "-", {})["epoch"]
