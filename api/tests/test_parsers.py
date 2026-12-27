"""Tests for the parsers of iw, /proc/asound/cards and amixer output, with samples from streamy."""

import unittest
from pathlib import Path

from streamy_api import parsers

SAMPLES = Path(__file__).parent / "samples"


def sample(name: str) -> str:
    return (SAMPLES / name).read_text()


class IwLink(unittest.TestCase):
    def test_connected(self):
        self.assertEqual(parsers.parse_iw_link(sample("iw-link-connected.txt")), {
            "connected": True,
            "ssid": "example-net",
            "frequency_mhz": 5240.0,
            "signal_dbm": -75,
            "rx_bitrate_mbps": 150.0,
            "tx_bitrate_mbps": 175.5,
        })

    def test_not_connected(self):
        self.assertEqual(parsers.parse_iw_link(sample("iw-link-disconnected.txt")),
                         {"connected": False})


class AsoundCards(unittest.TestCase):
    def test_dac(self):
        self.assertEqual(parsers.parse_asound_cards(sample("asound-cards.txt")), [{
            "index": 0,
            "id": "sndrpihifiberry",
            "driver": "HifiberryDacp",
            "name": "snd_rpi_hifiberry_dacplus",
        }])

    def test_no_cards(self):
        self.assertEqual(parsers.parse_asound_cards("--- no soundcards ---\n"), [])


class AmixerControl(unittest.TestCase):
    def test_digital(self):
        self.assertEqual(parsers.parse_amixer_control(sample("amixer-digital.txt")), {
            "control": "Digital",
            "min": 0,
            "max": 207,
            "channels": {
                "Front Left": {"value": 207, "percent": 100, "db": 0.0, "on": True},
                "Front Right": {"value": 207, "percent": 100, "db": 0.0, "on": True},
            },
        })

    def test_unexpected_output_raises(self):
        with self.assertRaises(ValueError):
            parsers.parse_amixer_control("amixer: Unable to find simple control 'Digital',0\n")


if __name__ == "__main__":
    unittest.main()
