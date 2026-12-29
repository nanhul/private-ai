"""Loopback service readiness checks for the desktop launcher."""
import json
import socket
import sys
import urllib.error
import urllib.request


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
    except (urllib.error.HTTPError, ValueError):
        return "conflict"
    except (OSError, urllib.error.URLError):
        # A failed HTTP request can also mean an occupied, non-HTTP port.
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return "conflict"
        except ConnectionRefusedError:
            return "absent"
        except OSError:
            return "conflict"


if __name__ == "__main__":
    states = [status(name) for name in sys.argv[1:]]
    sys.exit(2 if "conflict" in states else 1 if "absent" in states else 0)
