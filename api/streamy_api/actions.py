"""Commands that reboot and shut down the Pi.

The service user has no root rights. systemctl asks systemd-logind, and a polkit rule
lets the service user reboot and power off.
"""

from collections.abc import Callable


def system_actions(run: Callable[[list[str]], object]) -> dict[str, Callable[[], None]]:
    """Return the actions by name. run executes one command."""
    return {
        "reboot": lambda: run(["systemctl", "reboot"]),
        "shutdown": lambda: run(["systemctl", "poweroff"]),
    }
