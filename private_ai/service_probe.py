"""Loopback service readiness checks for the desktop launcher."""
import http.client
import json
import sys
import urllib.error
import urllib.request
if __package__:
    from .ports import assistant_port, loopback_available
else:
    from ports import assistant_port, loopback_available


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


SERVICES = {
    "ollama": (11435, "/api/version", {"version": str}),
    "assistant": (8765, "/api/launcher-health", {"service": "private-ai-companion"}),
    "webui": (8088, "/health", {"status": True}),
}


def status(name):
    """Return ready, absent or conflict. Never follow redirects or use proxies."""
    port, path, expected = SERVICES[name]
    if name == "assistant":
        port = assistant_port()
    # On Windows, timed loopback connects can stall even when no service is
    # listening. A successful exclusive bind establishes that the port is free
    # at this instant without waiting for an HTTP timeout.
    if loopback_available(port):
        return "absent"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(f"http://127.0.0.1:{port}{path}", timeout=2) as response:
            data = json.loads(response.read(4096))
            if response.status != 200 or not isinstance(data, dict):
                return "conflict"
            for key, value in expected.items():
                actual = data.get(key)
                if value is str:
                    if not isinstance(actual, str) or not actual:
                        return "conflict"
                elif actual != value or type(actual) is not type(value):
                    return "conflict"
            return "ready"
    except (urllib.error.HTTPError, http.client.HTTPException, ValueError, RecursionError):
        return "conflict"
    except (OSError, urllib.error.URLError):
        # A network timeout can occur even with no listener on Windows.
        # An exclusive bind also detects non-HTTP listeners without relying
        # on a timed connect. Never treat a failed HTTP request as ready.
        return "absent" if loopback_available(port) else "conflict"


def main(names):
    """Return 2 for invalid checks or probe failures, never the absent code."""
    if not names or any(name not in SERVICES for name in names):
        return 2
    try:
        states = [status(name) for name in names]
    except (ValueError, OSError, KeyError, http.client.HTTPException, RecursionError):
        return 2
    return 2 if "conflict" in states else 1 if "absent" in states else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
