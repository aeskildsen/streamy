"""Tests for the script that push.py runs on the Pi.

Run from the repository root: python3 -m unittest discover -s image
"""

import tempfile
import unittest
from pathlib import Path

import push


def make_substage(files: dict[str, str]) -> Path:
    folder = Path(tempfile.mkdtemp()) / "04-test"
    folder.mkdir()
    for name, text in files.items():
        (folder / name).write_text(text)
    return folder


class RemoteScript(unittest.TestCase):
    def test_pi_gen_order_then_restart(self):
        substage = make_substage({
            "01-run-chroot.sh": "main\n",
            "00-run.sh": "install x\n",
            "00-packages": "iw\nvim\n",
            "00-run-chroot.sh": "main\n",
        })
        script = push.remote_script(substage, ["streamy-api"])
        lines = [line for line in script.splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines, [
            "set -euo pipefail",
            'cd "$(dirname "$0")"',
            "apt-get install -y --no-install-recommends iw vim",
            "ROOTFS_DIR=/ bash -e 00-run.sh",
            "bash 00-run-chroot.sh < /dev/null",
            "bash 01-run-chroot.sh < /dev/null",
            "systemctl daemon-reload",
            "systemctl restart streamy-api",
        ])

    def test_refuses_scripts_that_need_pi_gen(self):
        for text in ('on_chroot << EOF\n', 'cp x "${WORK_DIR}/y"\n'):
            with self.subTest(text=text):
                substage = make_substage({"00-run.sh": text})
                with self.assertRaises(push.PushError):
                    push.remote_script(substage, [])


if __name__ == "__main__":
    unittest.main()
