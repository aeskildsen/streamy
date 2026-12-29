"""Tests for the wiring of the endpoints to the system, with a fake system that holds samples."""

import unittest
from pathlib import Path

from streamy_api import sources

SAMPLES = Path(__file__).parent / "samples"


DISKS = {
    "/": (481_000_000, 480_000_000),
    "/media/root-ro": (5_200_000_000, 3_000_000_000),
    "/data": (2_600_000_000, 2_500_000_000),
}
CMDLINE = "console=serial0,115200 root=PARTUUID=111ef4ee-02 rootwait"
UPDATE_JSON = '{"last_attempt": "2026-12-28T19:57:06+00:00", "result": "ok", "last_success": "2026-12-28T19:57:06+00:00"}'


class FakeSystem:
    """A Pi with the read-only root on, the data partition, and one update done."""

    def __init__(self, fail=(), overlay=True, data=True, next_boot=True):
        self.fail = set(fail)
        self.mounts = {"/"} | ({"/media/root-ro"} if overlay else set()) | ({"/data"} if data else set())
        self.files = {
            "/proc/uptime": "111.58 383.33\n",
            "/proc/loadavg": "0.64 0.40 0.16 2/170 919\n",
            "/sys/class/thermal/thermal_zone0/temp": "43470\n",
            "/proc/sys/kernel/osrelease": "6.18.65+rpt-rpi-v8\n",
            "/etc/os-release": 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nNAME="Debian GNU/Linux"\n',
            "/proc/device-tree/model": "Raspberry Pi 3 Model B Plus Rev 1.3\0",
            "/proc/asound/cards": (SAMPLES / "asound-cards.txt").read_text(),
            "/boot/firmware/cmdline.txt":
                CMDLINE + (" overlayroot=tmpfs:recurse=0" if next_boot else "") + "\n",
        }
        if data:
            self.files["/data/streamy/update.json"] = UPDATE_JSON + "\n"
        self.commands = {
            ("vcgencmd", "get_throttled"): "throttled=0x50005\n",
            ("/usr/sbin/iw", "dev", "wlan0", "link"): (SAMPLES / "iw-link-connected.txt").read_text(),
            ("systemctl", "show", "--property=ActiveState", "--value", "shairport-sync"): "active\n",
            ("systemctl", "show", "--property=ActiveState", "--value", "nqptp"): "failed\n",
            ("shairport-sync", "-V"): "5.9-AirPlay2-smi11-OpenSSL-Avahi-ALSA-soxr-metadata-dbus-mrp-sysconfdir:/etc\n",
            ("nqptp", "-V"): "Version: 1.2.9. Shared Memory Interface Version: smi11.\n",
            ("amixer", "-c", "sndrpihifiberry", "sget", "Digital"): (SAMPLES / "amixer-digital.txt").read_text(),
            tuple(sources.airplay.GET_ALL): (SAMPLES / "dbus-remotecontrol-playing.json").read_text(),
        }

    def run(self, command):
        if command[0] in self.fail:
            raise FileNotFoundError(command[0])
        return self.commands[tuple(command)]

    def read(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    def disk_usage(self, path):
        assert path in self.mounts
        return DISKS[path]

    def is_mount(self, path):
        return path in self.mounts


class State(unittest.TestCase):
    def test_all_parts(self):
        state = sources.endpoints(FakeSystem())["state"]()
        self.assertEqual(state["uptime_seconds"], 111.58)
        self.assertEqual(state["load"], [0.64, 0.40, 0.16])
        self.assertEqual(state["cpu_temperature_c"], 43.5)
        self.assertTrue(state["power"]["now"]["under_voltage"])
        self.assertEqual(state["wifi"]["signal_dbm"], -75)
        self.assertEqual(state["services"], {"shairport-sync": "active", "nqptp": "failed"})
        self.assertEqual(state["disk"], {
            "root": {"total_bytes": 5_200_000_000, "free_bytes": 3_000_000_000},
            "data": {"total_bytes": 2_600_000_000, "free_bytes": 2_500_000_000},
            "overlay": {"total_bytes": 481_000_000, "free_bytes": 480_000_000},
        })
        self.assertEqual(state["read_only"], {"now": True, "next_boot": True})
        self.assertEqual(state["update"], {
            "last_attempt": "2026-12-28T19:57:06+00:00",
            "last_success": "2026-12-28T19:57:06+00:00",
            "result": "ok",
            "in_progress": False,
        })
        self.assertEqual(state["versions"], {
            "os": "Debian GNU/Linux 13 (trixie)",
            "kernel": "6.18.65+rpt-rpi-v8",
            "shairport_sync": "5.9-AirPlay2-smi11-OpenSSL-Avahi-ALSA-soxr-metadata-dbus-mrp-sysconfdir:/etc",
            "nqptp": "Version: 1.2.9. Shared Memory Interface Version: smi11.",
        })

    def test_missing_command_shows_as_an_error_in_its_part_only(self):
        state = sources.endpoints(FakeSystem(fail={"/usr/sbin/iw"}))["state"]()
        self.assertIn("error", state["wifi"])
        self.assertEqual(state["uptime_seconds"], 111.58)


    def test_read_only_root_off(self):
        state = sources.endpoints(FakeSystem(overlay=False, next_boot=False))["state"]()
        # Without the overlay, / is the root partition on the card.
        self.assertEqual(state["disk"]["root"], {"total_bytes": 481_000_000, "free_bytes": 480_000_000})
        self.assertIsNone(state["disk"]["overlay"])
        self.assertEqual(state["read_only"], {"now": False, "next_boot": False})

    def test_update_cycle_running(self):
        pi = FakeSystem(overlay=False, next_boot=True)
        pi.files["/boot/firmware/streamy-update"] = "1\n"
        state = sources.endpoints(pi)["state"]()
        self.assertTrue(state["update"]["in_progress"])
        self.assertEqual(state["read_only"], {"now": False, "next_boot": True})

    def test_no_data_partition(self):
        state = sources.endpoints(FakeSystem(data=False))["state"]()
        self.assertIsNone(state["disk"]["data"])
        # No state file: no update was recorded yet.
        self.assertEqual(state["update"], {
            "last_attempt": None, "last_success": None, "result": None, "in_progress": False})

    def test_word_must_match_exactly(self):
        pi = FakeSystem(next_boot=False)
        pi.files["/boot/firmware/cmdline.txt"] = CMDLINE + " overlayroot=disabled\n"
        self.assertFalse(sources.endpoints(pi)["state"]()["read_only"]["next_boot"])


class Hardware(unittest.TestCase):
    def test_parts(self):
        hardware = sources.endpoints(FakeSystem())["hardware"]()
        self.assertEqual(hardware["model"], "Raspberry Pi 3 Model B Plus Rev 1.3")
        self.assertEqual(hardware["sound_cards"][0]["id"], "sndrpihifiberry")
        self.assertEqual(hardware["dac_mixer"]["channels"]["Front Left"]["db"], 0.0)


class Airplay(unittest.TestCase):
    def test_session(self):
        session = sources.endpoints(FakeSystem())["airplay"]()
        self.assertEqual(session["track"]["title"], "One Christmas At a Time")


if __name__ == "__main__":
    unittest.main()
