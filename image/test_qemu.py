import unittest

import qemu_test

FIRST = "console=serial0,115200 console=tty1 root=PARTUUID=f74e3994-02 rootfstype=ext4 fsck.repair=yes rootwait resize cfg80211.ieee80211_regdom=DK"
LATER = "console=serial0,115200 console=tty1 root=PARTUUID=0a1b2c3d-02 rootfstype=ext4 fsck.repair=yes rootwait cfg80211.ieee80211_regdom=DK overlayroot=tmpfs:recurse=0"


class KernelCmdlineTest(unittest.TestCase):
    def test_first_boot_keeps_resize(self):
        words = qemu_test.kernel_cmdline("f74e3994", FIRST).split()
        self.assertIn("resize", words)
        self.assertIn("root=PARTUUID=f74e3994-02", words)
        self.assertIn("console=ttyAMA1,115200", words)

    def test_later_boot_takes_the_overlay_word(self):
        words = qemu_test.kernel_cmdline("0a1b2c3d", LATER).split()
        self.assertIn("overlayroot=tmpfs:recurse=0", words)
        self.assertNotIn("resize", words)

    def test_card_console_is_not_used(self):
        # QEMU's PL011 is ttyAMA1; the card's serial0 would stop the boot.
        self.assertNotIn("console=serial0,115200", qemu_test.kernel_cmdline("0a1b2c3d", LATER).split())


class RootIdTest(unittest.TestCase):
    def test_reads_the_disk_id(self):
        self.assertEqual(qemu_test.root_id(LATER), "0a1b2c3d")

    def test_no_root_is_an_error(self):
        with self.assertRaises(qemu_test.TestError):
            qemu_test.root_id("console=tty1")


class FailedUnitsTest(unittest.TestCase):
    def test_qemu_only_failure_is_ignored(self):
        out = "rpi-eeprom-update.service loaded failed failed Check for Raspberry Pi EEPROM updates\n"
        self.assertEqual(qemu_test.failed_units(out), set())

    def test_other_failure_counts(self):
        out = "data.mount loaded failed failed /data\nrpi-eeprom-update.service loaded failed failed x\n"
        self.assertEqual(qemu_test.failed_units(out), {"data.mount"})


if __name__ == "__main__":
    unittest.main()
