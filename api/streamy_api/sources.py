"""The endpoints of the device API, wired to the system through a System object.

Tests give a fake System. __main__ gives LocalSystem.
"""

import json
import os
import shlex
import shutil
import subprocess
from collections.abc import Callable
from typing import Protocol

from . import airplay, parsers, power
from .server import collect

# Debian puts iw in /usr/sbin, which is not in the PATH of a normal user.
IW = "/usr/sbin/iw"
DAC_CARD, DAC_CONTROL = "sndrpihifiberry", "Digital"
SERVICES = ("shairport-sync", "nqptp")

# The read-only root and the update cycle (image sub-stages 06-readonly and 07-update).
# With the read-only root on, / is a RAM overlay, and the root partition is under it.
OVERLAY_LOWER = "/media/root-ro"
DATA = "/data"
CMDLINE = "/boot/firmware/cmdline.txt"
OVERLAY_WORD = "overlayroot=tmpfs:recurse=0"
UPDATE_STATE = "/data/streamy/update.json"
UPDATE_MARKER = "/boot/firmware/streamy-update"


class System(Protocol):
    def run(self, command: list[str]) -> str: ...
    def read(self, path: str) -> str: ...
    def disk_usage(self, path: str) -> tuple[int, int]: ...
    def is_mount(self, path: str) -> bool: ...


class LocalSystem:
    def run(self, command: list[str]) -> str:
        """Run a command and return its output. Raise if it fails or takes more than 10 s."""
        result = subprocess.run(command, capture_output=True, text=True, timeout=10,
                                stdin=subprocess.DEVNULL)
        if result.returncode != 0:
            raise RuntimeError(f"{shlex.join(command)} exited with status {result.returncode}: "
                               f"{result.stderr.strip()}")
        return result.stdout

    def read(self, path: str) -> str:
        with open(path, encoding="utf-8") as file:
            return file.read()

    def disk_usage(self, path: str) -> tuple[int, int]:
        usage = shutil.disk_usage(path)
        return usage.total, usage.free

    def is_mount(self, path: str) -> bool:
        return os.path.ismount(path)


def endpoints(system: System) -> dict[str, Callable[[], object]]:
    def os_name() -> str:
        for line in system.read("/etc/os-release").splitlines():
            key, _, value = line.partition("=")
            if key == "PRETTY_NAME":
                return shlex.split(value)[0]
        raise ValueError("no PRETTY_NAME in /etc/os-release")

    def usage(path: str) -> dict:
        total, free = system.disk_usage(path)
        return {"total_bytes": total, "free_bytes": free}

    def overlay_on() -> bool:
        return system.is_mount(OVERLAY_LOWER)

    def disk() -> dict:
        """The root and data partitions and the RAM overlay. None for a part that is not there."""
        on = overlay_on()
        return collect({
            "root": lambda: usage(OVERLAY_LOWER if on else "/"),
            "data": lambda: usage(DATA) if system.is_mount(DATA) else None,
            # When the overlay is full, writes to / fail until the next boot.
            "overlay": lambda: usage("/") if on else None,
        })

    def read_only() -> dict:
        return {"now": overlay_on(), "next_boot": OVERLAY_WORD in system.read(CMDLINE).split()}

    def update() -> dict:
        try:
            state = json.loads(system.read(UPDATE_STATE))
        except FileNotFoundError:
            state = {}
        try:
            system.read(UPDATE_MARKER)
            in_progress = True
        except FileNotFoundError:
            in_progress = False
        return {
            "last_attempt": state.get("last_attempt"),
            "last_success": state.get("last_success"),
            "result": state.get("result"),
            "in_progress": in_progress,
        }

    def state() -> dict:
        return collect({
            "uptime_seconds": lambda: float(system.read("/proc/uptime").split()[0]),
            "load": lambda: [float(v) for v in system.read("/proc/loadavg").split()[:3]],
            "cpu_temperature_c": lambda: round(
                int(system.read("/sys/class/thermal/thermal_zone0/temp")) / 1000, 1),
            "power": lambda: power.decode_throttled(system.run(["vcgencmd", "get_throttled"])),
            "wifi": lambda: parsers.parse_iw_link(system.run([IW, "dev", "wlan0", "link"])),
            "services": lambda: collect({
                name: lambda name=name: system.run(
                    ["systemctl", "show", "--property=ActiveState", "--value", name]).strip()
                for name in SERVICES}),
            "disk": disk,
            "read_only": read_only,
            "update": update,
            "versions": lambda: collect({
                "os": os_name,
                "kernel": lambda: system.read("/proc/sys/kernel/osrelease").strip(),
                "shairport_sync": lambda: system.run(["shairport-sync", "-V"]).strip(),
                "nqptp": lambda: system.run(["nqptp", "-V"]).strip(),
            }),
        })

    def hardware() -> dict:
        return collect({
            "model": lambda: system.read("/proc/device-tree/model").rstrip("\0\n"),
            "sound_cards": lambda: parsers.parse_asound_cards(system.read("/proc/asound/cards")),
            "dac_mixer": lambda: parsers.parse_amixer_control(
                system.run(["amixer", "-c", DAC_CARD, "sget", DAC_CONTROL])),
        })

    return {
        "state": state,
        "hardware": hardware,
        "airplay": lambda: airplay.read_session(system.run),
    }
