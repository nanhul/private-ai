"""Defense in depth for Python services. Permit only loopback sockets."""
import os

if os.environ.get("LOCAL_AI_OFFLINE_GUARD") == "1":
    import ipaddress
    import socket

    def local(host):
        if isinstance(host, bytes):
            host = host.decode("ascii")
        if host in ("localhost", None):
            return True
        try:
            return ipaddress.ip_address(host.split("%")[0]).is_loopback
        except (ValueError, AttributeError):
            return False

    original_getaddrinfo = socket.getaddrinfo
    def getaddrinfo(host, *args, **kwargs):
        if not local(host):
            raise PermissionError("External network access is disabled")
        return original_getaddrinfo(host, *args, **kwargs)
    socket.getaddrinfo = getaddrinfo
    original_socket = socket.socket

    class LocalSocket(original_socket):
        def connect(self, address):
            if self.family in (socket.AF_INET, socket.AF_INET6) and not local(address[0]):
                raise PermissionError("External network access is disabled")
            return super().connect(address)

        def connect_ex(self, address):
            if self.family in (socket.AF_INET, socket.AF_INET6) and not local(address[0]):
                raise PermissionError("External network access is disabled")
            return super().connect_ex(address)

        def sendto(self, data, *args):
            address = args[-1]
            if self.family in (socket.AF_INET, socket.AF_INET6) and not local(address[0]):
                raise PermissionError("External network access is disabled")
            return super().sendto(data, *args)
    socket.socket = LocalSocket
