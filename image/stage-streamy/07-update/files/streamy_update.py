#!/usr/bin/python3
"""Install updates with the read-only root turned off, then turn it on again.

The update cycle has two parts, with a reboot after each:

- start: leave a marker file on the boot partition, turn the read-only root off, reboot.
- apply: runs at boot when the marker exists and the root is writable. Install the updates,
  remove the marker, turn the read-only root on, reboot.

check runs every night from a timer. It calls start when an update is due and no music plays.

Usage: streamy-update check | start | apply | status
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

MARKER = Path("/boot/firmware/streamy-update")
STATE = Path("/data/streamy/update.json")
INTERVAL = timedelta(days=30)
# A power cut or a hang during apply leaves the marker, so apply runs again at the next boot.
# After this many attempts, apply turns the read-only root on without an update.
MAX_ATTEMPTS = 3
AIRPLAY_URL = "http://127.0.0.1:8080/api/airplay"

UPDATE_COMMANDS = [
    ["dpkg", "--configure", "-a"],
    ["apt-get", "update"],
    # Keep the local version of a changed configuration file, with no question.
    ["apt-get", "-y", "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold",
     "full-upgrade"],
    # Remove old kernels: root has a fixed size.
    ["apt-get", "-y", "--purge", "autoremove"],
    ["apt-get", "clean"],
]


class UpdateError(Exception):
    pass


class System:
    """The real Pi. The tests replace it."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def overlay_on(self) -> bool:
        return os.path.ismount("/media/root-ro")

    def data_mounted(self) -> bool:
        return os.path.ismount("/data")

    def clock_synced(self) -> bool:
        # Without a real-time clock, the time can be wrong until NTP has set it.
        return Path("/run/systemd/timesync/synchronized").exists()

    def playing(self) -> bool | None:
        """Return whether AirPlay plays, or None when the API gives no answer."""
        try:
            with urllib.request.urlopen(AIRPLAY_URL, timeout=10) as reply:
                return bool(json.load(reply).get("playing"))
        except (OSError, ValueError):
            return None

    def read_state(self) -> dict:
        try:
            return json.loads(STATE.read_text())
        except (OSError, ValueError):
            return {}

    def write_state(self, state: dict) -> None:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".new")
        tmp.write_text(json.dumps(state, indent=1) + "\n")
        tmp.replace(STATE)

    def read_marker(self) -> int | None:
        try:
            return int(MARKER.read_text().strip() or 0)
        except FileNotFoundError:
            return None
        except ValueError:
            return 0

    def _boot_rw(self, change) -> None:
        """Run change with the boot partition writable, and make it read-only again if it was."""
        ro = "ro" in self._boot_options()
        if ro:
            subprocess.run(["mount", "-o", "remount,rw", "/boot/firmware"], check=True)
        try:
            change()
            os.sync()
        finally:
            if ro:
                subprocess.run(["mount", "-o", "remount,ro", "/boot/firmware"], check=False)

    @staticmethod
    def _boot_options() -> list[str]:
        out = subprocess.run(["findmnt", "-no", "OPTIONS", "/boot/firmware"], capture_output=True,
                             text=True, check=True).stdout
        return out.strip().split(",")

    def write_marker(self, attempts: int) -> None:
        self._boot_rw(lambda: MARKER.write_text(f"{attempts}\n"))

    def remove_marker(self) -> None:
        self._boot_rw(lambda: MARKER.unlink(missing_ok=True))

    def run(self, cmd: list[str]) -> int:
        print("+", " ".join(cmd), flush=True)
        return subprocess.run(cmd, check=False).returncode

    def reboot(self) -> None:
        subprocess.run(["systemctl", "--no-block", "reboot"], check=False)


def due(state: dict, now: datetime) -> bool:
    try:
        last = datetime.fromisoformat(state["last_success"])
    except (KeyError, TypeError, ValueError):
        return True
    return now - last >= INTERVAL


def check(pi) -> str:
    """Start the update cycle if it is due and allowed now. Return what was done and why."""
    if not pi.overlay_on():
        return "skip: the read-only root is off, so somebody works on the Pi"
    if not pi.data_mounted():
        return "skip: no data partition for the update state"
    if not pi.clock_synced():
        return "skip: the clock is not synchronised"
    if not due(pi.read_state(), pi.now()):
        return "skip: not due"
    if pi.playing():
        return "skip: music plays"
    start(pi)
    return "start"


def start(pi) -> None:
    pi.write_marker(0)
    if pi.run(["streamy-overlay", "off"]) != 0:
        pi.remove_marker()
        raise UpdateError("streamy-overlay off failed")
    pi.reboot()


def apply(pi) -> None:
    """Install the updates, then always turn the read-only root on and reboot."""
    if pi.overlay_on():
        # The marker cannot have an effect with the overlay on. Remove it, so it does not act later.
        pi.remove_marker()
        return
    attempts = (pi.read_marker() or 0) + 1
    pi.write_marker(attempts)
    if attempts > MAX_ATTEMPTS:
        result = f"gave up after {MAX_ATTEMPTS} attempts"
    else:
        # A kernel update writes the kernel and the initramfs to the boot partition.
        result = "ok"
        for cmd in [["mount", "-o", "remount,rw", "/boot/firmware"], *UPDATE_COMMANDS]:
            if pi.run(cmd) != 0:
                result = "failed: " + " ".join(cmd)
                break
    print("update:", result, flush=True)
    if pi.data_mounted():
        state = pi.read_state()
        now = pi.now().isoformat()
        state["last_attempt"] = now
        state["result"] = result
        if result == "ok":
            state["last_success"] = now
        pi.write_state(state)
    pi.remove_marker()
    pi.run(["streamy-overlay", "on"])
    pi.reboot()


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("check", "start", "apply", "status"):
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    pi = System()
    if argv[0] == "status":
        print(json.dumps(pi.read_state(), indent=1))
        print("marker:", "none" if pi.read_marker() is None else pi.read_marker())
        return 0
    if os.geteuid() != 0:
        print("streamy-update: run as root", file=sys.stderr)
        return 1
    try:
        if argv[0] == "check":
            print(check(pi))
        elif argv[0] == "start":
            start(pi)
        else:
            apply(pi)
    except (UpdateError, OSError, subprocess.CalledProcessError) as error:
        print("streamy-update:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
