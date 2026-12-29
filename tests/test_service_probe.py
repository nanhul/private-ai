import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from private_ai import service_probe


class ProbeTests(unittest.TestCase):
    def test_identity_required(self):
        for body, expected in [(b'{"service":"private-ai-companion"}', "ready"),
                               (b'{"service":"other"}', "conflict"),
                               (b'[]', "conflict")]:
            with self.subTest(body=body):
                response = MagicMock(status=200)
                response.read.return_value = body
                with patch("urllib.request.OpenerDirector.open", return_value=response):
                    response.__enter__.return_value = response
                    self.assertEqual(service_probe.status("assistant"), expected)

    def test_redirect_handler_rejects_redirect(self):
        handler = service_probe.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, "", {}, "https://example.invalid"))
        error = urllib.error.HTTPError("http://127.0.0.1/", 302, "redirect", {}, None)
        with patch("urllib.request.OpenerDirector.open", side_effect=error):
            self.assertEqual(service_probe.status("assistant"), "conflict")

    def test_unavailable_vs_occupied(self):
        for name, (port, _, _) in service_probe.SERVICES.items():
            for available, expected in ((True, "absent"), (False, "conflict")):
                with self.subTest(name=name, available=available), \
                        patch("urllib.request.OpenerDirector.open",
                              side_effect=urllib.error.URLError(TimeoutError("timeout"))), \
                        patch.object(service_probe, "loopback_available", return_value=available) as bind:
                    self.assertEqual(service_probe.status(name), expected)
                    bind.assert_called_once_with(port)

    def test_http_errors_never_fall_back_to_bind(self):
        error = urllib.error.HTTPError("http://127.0.0.1/", 404, "missing", {}, None)
        with patch("urllib.request.OpenerDirector.open", side_effect=error), \
                patch.object(service_probe, "loopback_available") as bind:
            self.assertEqual(service_probe.status("assistant"), "conflict")
            bind.assert_not_called()

    def test_bind_failure_means_occupied(self):
        from private_ai import ports

        sock = MagicMock()
        sock.__enter__.return_value = sock
        sock.bind.side_effect = OSError("address in use")
        with patch("private_ai.ports.socket.socket", return_value=sock):
            self.assertFalse(ports.loopback_available(11435))

    def test_webui_requires_boolean(self):
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        response.read.return_value = b'{"status":1}'
        with patch("urllib.request.OpenerDirector.open", return_value=response):
            self.assertEqual(service_probe.status("webui"), "conflict")


if __name__ == "__main__":
    unittest.main()
