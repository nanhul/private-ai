import os
from contextlib import closing
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from private_ai import bridge_client, bridge_security as security, server

TOKEN = "synthetic-token"
NONCE = "00112233445566778899aabbccddeeff"
EPOCH = "11223344556677889900aabbccddeeff"
VECTOR = {"iv": "AAECAwQFBgcICQoL",
          "data": "XS2R2WSzJzzWCtkEuCQfkEw87FrlAArivwLjZO3Per5sQ0tqCYI=",
          "mac": "0060aff1d2d682643b533fa50619e280ca6a3c7bc58865de6ebcc57b7cf81835"}


def test_cross_language_vector_and_context_binding():
    aad = security.aad("request", 8767, "POST", "/bridge/poll", "1700000000", NONCE, EPOCH)
    assert security.unseal(TOKEN, aad, VECTOR) == {"instance": "Grüße"}
    with patch("private_ai.bridge_security.secrets.token_bytes", return_value=bytes(range(12))):
        assert security.seal(TOKEN, aad, {"instance": "Grüße"}) == VECTOR
    for changed in (
        security.aad("response", 8767, "POST", "/bridge/poll", "1700000000", NONCE, EPOCH),
        security.aad("request", 8768, "POST", "/bridge/poll", "1700000000", NONCE, EPOCH),
        security.aad("request", 8767, "POST", "/bridge/reply", "1700000000", NONCE, EPOCH),
        security.aad("request", 8767, "POST", "/bridge/poll", "1700000000", "0" * 32, EPOCH),
    ):
        with pytest.raises(ValueError):
            security.unseal(TOKEN, changed, VECTOR)


def test_replay_expiry_and_restart():
    headers, envelope, context = bridge_client.prepare(TOKEN, 8767, "/bridge/poll", security.EPOCH,
                                                       {"instance": "synthetic"})
    import json
    raw = json.dumps(envelope).encode()
    now = int(context[3])
    with patch.dict(security._seen, {}, clear=True):
        security.accept(TOKEN, 8767, "POST", "/bridge/poll", headers, raw, now=now)
        with pytest.raises(ValueError):
            security.accept(TOKEN, 8767, "POST", "/bridge/poll", headers, raw, now=now)
        with pytest.raises(ValueError):
            security.accept(TOKEN, 8767, "POST", "/bridge/poll", headers, raw, now=now + 61)
        with patch.object(security, "EPOCH", "0" * 32), pytest.raises(ValueError):
            security.accept(TOKEN, 8767, "POST", "/bridge/poll", headers, raw, now=now)


def test_server_rejects_bearer_and_verifies_encrypted_round_trip():
    with patch.dict(os.environ, {"LOCAL_AI_DEMO": "0", "LOCAL_AI_ASSISTANT_PORT": "8767"}), \
            patch.object(server, "BRIDGE", TOKEN), patch.dict(security._seen, {}, clear=True), \
            closing(TestClient(server.app, base_url="http://127.0.0.1:8767")) as client:
        assert client.post("/bridge/poll", headers={"Authorization": "Bearer " + TOKEN},
                           json={"instance": "synthetic"}).status_code == 401
        epoch = bridge_client.challenge(client, TOKEN, 8767)
        assert epoch == security.EPOCH
        with patch.object(server.broker, "heartbeat"), patch.object(server.broker, "poll", return_value=None), \
                patch.object(server.indexer, "heartbeat"):
            assert bridge_client.request(client, TOKEN, 8767, "/bridge/poll", epoch,
                                         {"instance": "synthetic"}) == {"request": None}
        headers, envelope, _ = bridge_client.prepare(TOKEN, 8768, "/bridge/poll", epoch, {})
        assert client.post("/bridge/poll", headers=headers, json=envelope).status_code == 401
