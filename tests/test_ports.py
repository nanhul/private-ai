import os
import unittest
from unittest.mock import MagicMock, patch

from private_ai import ports, service_probe


class PortTests(unittest.TestCase):
    def test_validation(self):
        for value in (0, 80, 65536, 8766, 8088, 11435, "invalid"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ports.validate_port(value)
        self.assertEqual(ports.validate_port("8767"), 8767)

    def test_suggest_skips_occupied_ports(self):
        with patch.object(ports, "available", side_effect=[False, True]) as available:
            self.assertEqual(ports.suggest(), 8768)
            self.assertEqual([call.args[0] for call in available.call_args_list], [8767, 8768])

    def test_suggest_handles_exhaustion(self):
        with patch.object(ports, "available", return_value=False):
            self.assertIsNone(ports.suggest())

    def test_probe_uses_selected_port(self):
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        response.read.return_value = b'{"service":"private-ai-companion"}'
        with patch.dict(os.environ, {"LOCAL_AI_ASSISTANT_PORT": "8767"}), \
                patch.object(service_probe, "loopback_available", return_value=False), \
                patch("urllib.request.OpenerDirector.open", return_value=response) as request:
            self.assertEqual(service_probe.status("assistant"), "ready")
            self.assertEqual(request.call_args.args[0], "http://127.0.0.1:8767/api/launcher-health")

    def test_bind_is_loopback_only(self):
        sock = MagicMock()
        sock.__enter__.return_value = sock
        with patch("private_ai.ports.socket.socket", return_value=sock):
            self.assertTrue(ports.available(8767))
        sock.bind.assert_called_once_with(("127.0.0.1", 8767))


if __name__ == "__main__":
    unittest.main()
