"""Launch Open WebUI with local-only defaults and the authenticated MCP endpoint."""
import json
import os
import subprocess
from pathlib import Path
from private_ai import core
from private_ai.ports import assistant_port

def configuration():
    core.init()
    exe = core.ROOT / ".webui-venv" / "Scripts" / "open-webui.exe"
    if not exe.exists():
        raise SystemExit("Install Open WebUI in .webui-venv first. See README.md.")
    connections = [{
    "type": "mcp", "url": f"http://127.0.0.1:{assistant_port()}/mcp",
    "auth_type": "bearer", "key": core.secret("mcp"),
    "info": {"id": "private-ai", "name": "Private AI", "description": "Local Thunderbird tools"},
    "config": {"enable": True},
    }]
    env = {**os.environ,
       "LOCAL_AI_OFFLINE_GUARD": "1",
       "PYTHONPATH": str(core.ROOT / "local_guard") + os.pathsep + os.environ.get("PYTHONPATH", ""),
       "NO_PROXY": "127.0.0.1,localhost,::1", "no_proxy": "127.0.0.1,localhost,::1",
       "CONTENT_SECURITY_POLICY": "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' ws://127.0.0.1:8088; media-src 'self' blob: data:; frame-ancestors 'none'",
       "XFRAME_OPTIONS": "DENY", "XCONTENT_TYPE": "nosniff", "REFERRER_POLICY": "no-referrer",
       "DATA_DIR": str(core.DATA / "webui"),
       "HF_HOME": str(core.DATA / "cache" / "huggingface"),
       "XDG_CACHE_HOME": str(core.DATA / "cache"),
       "TIKTOKEN_CACHE_DIR": str(core.DATA / "cache" / "tiktoken"),
       "WEBUI_SECRET_KEY": core.secret("webui"),
       "WEBUI_AUTH": "true", "ENABLE_SIGNUP": "false",
       "WEBUI_URL": "http://127.0.0.1:8088",
       "CORS_ALLOW_ORIGIN": "http://127.0.0.1:8088",
       "WEBUI_AUTH_COOKIE_SAME_SITE": "strict", "WEBUI_SESSION_COOKIE_SAME_SITE": "strict",
       "ENABLE_PERSISTENT_CONFIG": "false",
       "OLLAMA_BASE_URL": "http://127.0.0.1:11435",
       "ENABLE_OLLAMA_API": "true", "ENABLE_OPENAI_API": "false",
       "TOOL_SERVER_CONNECTIONS": json.dumps(connections),
       "OFFLINE_MODE": "true", "HF_HUB_OFFLINE": "1",
       "HF_HUB_DISABLE_TELEMETRY": "1", "ANONYMIZED_TELEMETRY": "false",
       "DO_NOT_TRACK": "true", "ENABLE_WEB_SEARCH": "false",
       "ENABLE_TOOLS": "false", "ENABLE_FUNCTIONS": "false", "ENABLE_TOOL_SERVERS": "true",
       "ENABLE_RUNTIMES": "false", "ENABLE_DIRECT_CONNECTIONS": "false",
       "ENABLE_CODE_EXECUTION": "false",
       "ENABLE_CODE_INTERPRETER": "false", "ENABLE_IMAGE_GENERATION": "false",
       "ENABLE_VERSION_UPDATE_CHECK": "false", "RAG_EMBEDDING_ENGINE": "ollama",
       "RAG_EMBEDDING_MODEL": "embeddinggemma:300m"}
    return [str(exe), "serve", "--host", "127.0.0.1", "--port", "8088"], env


if __name__ == "__main__":
    command, env = configuration()
    print("Open WebUI: http://127.0.0.1:8088", flush=True)
    print(f"Use the companion panel at http://127.0.0.1:{assistant_port()} for action approvals.", flush=True)
    raise SystemExit(subprocess.call(command, env=env))
