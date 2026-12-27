"""Tests for the wiring of the endpoints to the system, with a fake system that holds samples."""

import unittest
from pathlib import Path

from streamy_api import sources

SAMPLES = Path(__file__).parent / "samples"


class FakeSystem:
    def __init__(self, fail=()):
        self.fail = set(fail)
        self.files = {
            "/proc/uptime": "111.58 383.33\n",
            "/proc/loadavg": "0.64 0.40 0.16 2/170 919\n",
            "/sys/class/thermal/thermal_zone0/temp": "43470\n",
            "/proc/sys/kernel/osrelease": "6.18.65+rpt-rpi-v8\n",
            "/etc/os-release": 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nNAME="Debian GNU/Linux"\n',
            "/proc/device-tree/model": "Raspberry Pi 3 Model B Plus Rev 1.3\0",
            "/proc/asound/cards": (SAMPLES / "asound-cards.txt").read_text(),
        }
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
        return self.files[path]

    def disk_usage(self, path):
        assert path == "/"
        return 30177177600, 25930137600


class State(unittest.TestCase):
    def test_all_parts(self):
        state = sources.endpoints(FakeSystem())["state"]()
        self.assertEqual(state["uptime_seconds"], 111.58)
        self.assertEqual(state["load"], [0.64, 0.40, 0.16])
        self.assertEqual(state["cpu_temperature_c"], 43.5)
        self.assertTrue(state["power"]["now"]["under_voltage"])
        self.assertEqual(state["wifi"]["signal_dbm"], -75)
        self.assertEqual(state["services"], {"shairport-sync": "active", "nqptp": "failed"})
        self.assertEqual(state["disk"], {"total_bytes": 30177177600, "free_bytes": 25930137600})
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
