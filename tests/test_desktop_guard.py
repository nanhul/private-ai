import unittest
from unittest.mock import Mock

from private_ai.desktop_guard import ensure_assistant


class DesktopStartupTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.child = object()
        self.ready = Mock(return_value=False)
        self.start = Mock(side_effect=lambda *args: self.events.append("start") or self.child)
        self.wait = Mock(side_effect=lambda *args: self.events.append("wait"))
        self.verify = Mock(side_effect=lambda child: self.events.append("verify") or child is self.child)

    def prepare(self, desktop=True):
        ensure_assistant(desktop, self.ready, self.start, self.wait, ["synthetic"], {}, self.verify)

    def test_owned_start_finishes_before_webui_can_start(self):
        self.prepare()
        self.events.append("webui")
        self.assertEqual(self.events, ["start", "wait", "verify", "webui"])
        self.wait.assert_called_once_with("assistant")
        self.verify.assert_called_once_with(self.child)

    def test_existing_listener_is_rejected(self):
        self.ready.return_value = True
        with self.assertRaises(RuntimeError):
            self.prepare()
            self.events.append("webui")
        self.assertEqual(self.events, [])
        self.start.assert_not_called()

    def test_counterfeit_during_start_is_rejected(self):
        self.verify.side_effect = lambda child: False
        with self.assertRaises(RuntimeError):
            self.prepare()
            self.events.append("webui")
        self.assertEqual(self.events, ["start", "wait"])

    def test_failed_wait_never_verifies_or_continues(self):
        self.wait.side_effect = RuntimeError("synthetic failure")
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.verify.assert_not_called()

    def test_non_desktop_retains_existing_reuse(self):
        self.ready.return_value = True
        self.prepare(desktop=False)
        self.start.assert_not_called()
        self.verify.assert_not_called()


if __name__ == "__main__":
    unittest.main()

