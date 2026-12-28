"""Tests for streamy-update, the update cycle on the Pi.

Run from the repository root: python3 -m unittest discover -s image
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "stage-streamy" / "07-update" / "files"))

import streamy_update as su  # noqa: E402

NOW = datetime(2027, 1, 10, 3, 30, tzinfo=timezone.utc)


class FakeSystem:
    """Records the side effects. The fields give the state of the Pi."""

    def __init__(self, *, overlay=True, data=True, synced=True, playing=False, state=None,
                 marker=None, fail=None):
        self.overlay = overlay
        self.data = data
        self.synced = synced
        self.playing_now = playing
        self.state = dict(state or {})
        self.marker = marker
        self.fail = fail  # the first word of a command that fails
        self.calls = []

    def now(self):
        return NOW

    def overlay_on(self):
        return self.overlay

    def data_mounted(self):
        return self.data

    def clock_synced(self):
        return self.synced

    def playing(self):
        return self.playing_now

    def read_state(self):
        return dict(self.state)

    def write_state(self, state):
        self.calls.append("write_state")
        self.state = dict(state)

    def read_marker(self):
        return self.marker

    def write_marker(self, attempts):
        self.calls.append(f"marker {attempts}")
        self.marker = attempts

    def remove_marker(self):
        self.calls.append("remove marker")
        self.marker = None

    def run(self, cmd):
        self.calls.append(" ".join(cmd))
        return 1 if self.fail and cmd[0] == self.fail else 0

    def reboot(self):
        self.calls.append("reboot")


def ago(days):
    return (NOW - timedelta(days=days)).isoformat()


class CheckTest(unittest.TestCase):
    def test_due_and_idle_starts_the_cycle(self):
        pi = FakeSystem(state={"last_success": ago(31)})
        self.assertEqual(su.check(pi), "start")
        self.assertEqual(pi.calls, ["marker 0", "streamy-overlay off", "reboot"])

    def test_no_update_yet_is_due(self):
        pi = FakeSystem()
        self.assertEqual(su.check(pi), "start")

    def test_recent_update_is_not_due(self):
        pi = FakeSystem(state={"last_success": ago(29)})
        self.assertIn("not due", su.check(pi))
        self.assertEqual(pi.calls, [])

    def test_music_postpones(self):
        pi = FakeSystem(playing=True)
        self.assertIn("music", su.check(pi))
        self.assertEqual(pi.calls, [])

    def test_api_without_answer_does_not_block(self):
        pi = FakeSystem(playing=None)
        self.assertEqual(su.check(pi), "start")

    def test_overlay_off_by_hand_is_left_alone(self):
        pi = FakeSystem(overlay=False)
        self.assertIn("read-only root is off", su.check(pi))
        self.assertEqual(pi.calls, [])

    def test_no_data_partition_skips(self):
        pi = FakeSystem(data=False)
        self.assertIn("data partition", su.check(pi))
        self.assertEqual(pi.calls, [])

    def test_clock_not_synced_skips(self):
        pi = FakeSystem(synced=False)
        self.assertIn("clock", su.check(pi))
        self.assertEqual(pi.calls, [])

    def test_failed_overlay_off_removes_the_marker(self):
        pi = FakeSystem(fail="streamy-overlay")
        with self.assertRaises(su.UpdateError):
            su.start(pi)
        self.assertEqual(pi.marker, None)
        self.assertNotIn("reboot", pi.calls)


class ApplyTest(unittest.TestCase):
    def test_success_records_and_turns_the_overlay_on(self):
        pi = FakeSystem(overlay=False, marker=0)
        su.apply(pi)
        self.assertEqual(pi.calls[0], "marker 1")
        self.assertEqual(pi.calls[1:3], ["mount -o remount,rw /boot/firmware", "dpkg --configure -a"])
        self.assertIn("apt-get update", pi.calls)
        self.assertEqual(pi.calls[-3:], ["remove marker", "streamy-overlay on", "reboot"])
        self.assertEqual(pi.state["last_success"], NOW.isoformat())
        self.assertEqual(pi.state["last_attempt"], NOW.isoformat())
        self.assertEqual(pi.state["result"], "ok")

    def test_failure_still_turns_the_overlay_on(self):
        pi = FakeSystem(overlay=False, marker=0, state={"last_success": ago(40)}, fail="apt-get")
        su.apply(pi)
        self.assertEqual(pi.calls[-3:], ["remove marker", "streamy-overlay on", "reboot"])
        self.assertEqual(pi.state["last_success"], ago(40))
        self.assertIn("failed", pi.state["result"])
        # The first failing command stops the update.
        self.assertEqual(sum(c.startswith("apt-get") for c in pi.calls), 1)

    def test_too_many_attempts_gives_up_without_apt(self):
        pi = FakeSystem(overlay=False, marker=su.MAX_ATTEMPTS)
        su.apply(pi)
        self.assertFalse(any(c.startswith(("apt-get", "dpkg")) for c in pi.calls))
        self.assertIn("gave up", pi.state["result"])
        self.assertEqual(pi.calls[-3:], ["remove marker", "streamy-overlay on", "reboot"])

    def test_overlay_on_only_removes_the_marker(self):
        pi = FakeSystem(overlay=True, marker=0)
        su.apply(pi)
        self.assertEqual(pi.calls, ["remove marker"])

    def test_no_data_partition_still_updates(self):
        pi = FakeSystem(overlay=False, marker=0, data=False)
        su.apply(pi)
        self.assertIn("apt-get update", pi.calls)
        self.assertNotIn("write_state", pi.calls)
        self.assertEqual(pi.calls[-1], "reboot")


class DueTest(unittest.TestCase):
    def test_exactly_the_interval_is_due(self):
        self.assertTrue(su.due({"last_success": ago(30)}, NOW))

    def test_bad_date_is_due(self):
        self.assertTrue(su.due({"last_success": "yesterday"}, NOW))


if __name__ == "__main__":
    unittest.main()
