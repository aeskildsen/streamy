"""Tests for the decoder of the output of "vcgencmd get_throttled".

The samples are real output from streamy: 0x50005 with a weak power supply, 0x0 with a good one.
"""

import unittest

from streamy_api import power


class DecodeThrottled(unittest.TestCase):
    def test_good_supply_reports_no_problems(self):
        self.assertEqual(power.decode_throttled("throttled=0x0\n"), {
            "raw": "0x0",
            "now": {"under_voltage": False, "frequency_capped": False,
                    "throttled": False, "soft_temperature_limit": False},
            "since_boot": {"under_voltage": False, "frequency_capped": False,
                           "throttled": False, "soft_temperature_limit": False},
        })

    def test_weak_supply_reports_under_voltage_and_throttling(self):
        self.assertEqual(power.decode_throttled("throttled=0x50005\n"), {
            "raw": "0x50005",
            "now": {"under_voltage": True, "frequency_capped": False,
                    "throttled": True, "soft_temperature_limit": False},
            "since_boot": {"under_voltage": True, "frequency_capped": False,
                           "throttled": True, "soft_temperature_limit": False},
        })

    def test_problem_since_boot_only(self):
        result = power.decode_throttled("throttled=0x80000")
        self.assertEqual(result["now"]["soft_temperature_limit"], False)
        self.assertEqual(result["since_boot"]["soft_temperature_limit"], True)

    def test_unexpected_output_raises(self):
        for text in ("", "error=1 error_msg=\"Command not registered\"", "throttled=zz"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                power.decode_throttled(text)


if __name__ == "__main__":
    unittest.main()
