import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from private_ai import core


def test_batch_validation_and_pending_versions():
    core.init()
    results = core.stage_batch([
        {"function": "change_tags", "arguments": {"reference": "demo:1", "add": ["Invoice"]}},
        {"function": "unknown", "arguments": {}},
    ])
    assert results[0]["status"] == "pending"
    assert "error" in results[1]
    a = core.action(results[0]["id"])
    b = core.edit(a["id"], a["version"], {"reference": "demo:1", "add": ["Work"]})
    assert b["version"] == a["version"] + 1
    try:
        core.lock_action(a["id"], a["version"])
        assert False
    except ValueError:
        pass
