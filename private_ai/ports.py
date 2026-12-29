"""Loopback assistant port configuration and availability checks."""
import os
import socket
import sys

DEFAULT_ASSISTANT_PORT = 8765
OTHER_SERVICE_PORTS = {8766, 8088, 11435}


def validate_port(value):
    """Return a usable assistant port number, excluding other project services."""
    try:
        port = int(value)
    except (ValueError, TypeError):
        raise ValueError("Invalid assistant port") from None
    if not 1024 <= port <= 65535 or port in OTHER_SERVICE_PORTS:
        raise ValueError("Assistant port must be 1024–65535 and distinct from other services")
    return port


def assistant_port():
    return validate_port(os.environ.get("LOCAL_AI_ASSISTANT_PORT", DEFAULT_ASSISTANT_PORT))


def loopback_available(port):
    """Check an exclusive loopback bind without reserving the port."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def available(port):
    """Check an assistant port. The server still needs to bind it."""
    return loopback_available(validate_port(port))


def suggest():
    """Suggest a free alternate; availability is checked again by the server."""
    return next((port for port in range(8767, 8800) if available(port)), None)


if __name__ == "__main__":
    if sys.argv[1:] == ["suggest"]:
        port = suggest()
        if port is None:
            raise SystemExit(1)
        print(port)
    elif len(sys.argv) == 3 and sys.argv[1] == "available":
        raise SystemExit(0 if available(sys.argv[2]) else 1)
    else:
        raise SystemExit("Usage: python -m private_ai.ports suggest | available PORT")
