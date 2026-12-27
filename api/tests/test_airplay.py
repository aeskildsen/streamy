"""Tests for the AirPlay session reader, with D-Bus output captured from streamy."""

import unittest
from pathlib import Path

from streamy_api import airplay

SAMPLES = Path(__file__).parent / "samples"


class ParseSession(unittest.TestCase):
    def test_playing(self):
        text = (SAMPLES / "dbus-remotecontrol-playing.json").read_text()
        self.assertEqual(airplay.parse_session(text), {
            "playing": True,
            "player_state": "Playing",
            "sender": {"name": "Example iPhone", "ip": "192.0.2.10"},
            "track": {
                "title": "One Christmas At a Time",
                "artist": "Jonathan Coulton & John Roderick",
                "album": "One Christmas at a Time",
                "length_seconds": 182.3,
            },
            "airplay_volume_db": -6.05,
        })

    def test_idle(self):
        text = (SAMPLES / "dbus-remotecontrol-idle.json").read_text()
        self.assertEqual(airplay.parse_session(text), {
            "playing": False,
            "player_state": "Not Available",
            "sender": None,
            "track": None,
            "airplay_volume_db": None,
        })


class ReadSession(unittest.TestCase):
    def test_runs_busctl_and_parses_its_output(self):
        calls = []

        def run(command):
            calls.append(command)
            return (SAMPLES / "dbus-remotecontrol-idle.json").read_text()

        self.assertFalse(airplay.read_session(run)["playing"])
        self.assertEqual(calls, [[
            "busctl", "--system", "--json=short", "call", "org.gnome.ShairportSync",
            "/org/gnome/ShairportSync", "org.freedesktop.DBus.Properties", "GetAll", "s",
            "org.gnome.ShairportSync.RemoteControl",
        ]])


if __name__ == "__main__":
    unittest.main()
