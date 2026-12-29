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
        with patch("urllib.request.OpenerDirector.open", side_effect=urllib.error.URLError("failed")):
            with patch("socket.create_connection", side_effect=ConnectionRefusedError):
                self.assertEqual(service_probe.status("assistant"), "absent")
            with patch("socket.create_connection", return_value=MagicMock()):
                self.assertEqual(service_probe.status("assistant"), "conflict")

    def test_webui_requires_boolean(self):
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        response.read.return_value = b'{"status":1}'
        with patch("urllib.request.OpenerDirector.open", return_value=response):
            self.assertEqual(service_probe.status("webui"), "conflict")


if __name__ == "__main__":
    unittest.main()
