"""Tests for the commands that reboot and shut down the Pi, with a fake command runner."""

import unittest

from streamy_api import actions


class SystemActions(unittest.TestCase):
    def test_commands(self):
        calls = []
        acts = actions.system_actions(calls.append)
        acts["reboot"]()
        acts["shutdown"]()
        self.assertEqual(calls, [["systemctl", "reboot"], ["systemctl", "poweroff"]])


if __name__ == "__main__":
    unittest.main()
