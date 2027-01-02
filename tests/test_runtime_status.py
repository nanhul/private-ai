import asyncio

import httpx
import pytest

from private_ai import runtime_status as status


def test_gpu_csv_handles_partial_windows_readings():
    devices = status.parse_gpu_csv('"NVIDIA Test, GPU", 75, 1200, 16384\nOther, N/A, [N/A], 8192\n')
    assert devices == [
        {"name": "NVIDIA Test, GPU", "load_percent": 75, "used_mib": 1200, "total_mib": 16384},
        {"name": "Other", "load_percent": None, "used_mib": None, "total_mib": 8192},
    ]


@pytest.mark.parametrize("url", ["https://example.com", "http://192.168.1.1:11435", "http://user@127.0.0.1:11435",
                                "http://127.0.0.1:11435/?token=secret", "http://127.0.0.1:bad"])
def test_telemetry_rejects_nonlocal_or_ambiguous_urls(monkeypatch, url):
    monkeypatch.setenv("LOCAL_AI_OLLAMA_URL", url)
    assert status.local_ollama_url() is None
    assert asyncio.run(status.model_context("synthetic")) is None


def test_model_context_uses_loaded_local_model_only(monkeypatch):
    monkeypatch.setenv("LOCAL_AI_OLLAMA_URL", "http://127.0.0.1:11435")
    real_client = httpx.AsyncClient

    def handle(request):
        assert request.url.path == "/api/ps"
        return httpx.Response(200, json={"models": [{"name": "synthetic", "context_length": 8192}]})

    monkeypatch.setattr(status.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw))
    assert asyncio.run(status.model_context("synthetic")) == 8192
    assert asyncio.run(status.model_context("other")) is None


def test_generation_counters_and_estimated_headroom(monkeypatch):
    monkeypatch.setattr(status, "_generation", None)
    monkeypatch.setattr(status, "gpu_status", lambda: [])

    async def context(model):
        return 8192

    monkeypatch.setattr(status, "model_context", context)
    status.record_generation("synthetic", {"done": True, "prompt_eval_count": 1000, "eval_count": 50,
                                           "eval_duration": 2_000_000_000, "message": {"content": "private"}})
    result = asyncio.run(status.runtime_status("synthetic"))
    assert result["estimated_headroom"] == 7142
    assert result["tokens_per_second"] == 25
    assert result["last_generation_seconds_ago"] >= 0
    assert "private" not in str(result) and "private" not in str(status._generation)
    other = asyncio.run(status.runtime_status("other"))
    assert other["estimated_headroom"] is None and other["tokens_per_second"] is None


def test_missing_gpu_and_context_remain_unknown(monkeypatch):
    monkeypatch.setattr(status, "_generation", None)
    monkeypatch.setattr(status, "gpu_status", lambda: [])

    async def context(model):
        return None

    monkeypatch.setattr(status, "model_context", context)
    result = asyncio.run(status.runtime_status("synthetic"))
    assert result == {"gpus": [], "context_length": None, "estimated_headroom": None,
                      "tokens_per_second": None, "last_generation_seconds_ago": None}
