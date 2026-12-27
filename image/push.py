#!/usr/bin/env python3
"""Push one sub-stage of stage-streamy to a running streamy, with no new image.

Copies the sub-stage to the Pi and runs its scripts there in the order that pi-gen uses:
NN-packages (apt-get install), NN-run.sh (with ROOTFS_DIR=/), then NN-run-chroot.sh.
Then reloads systemd and restarts the given units. The scripts run through sudo, so ssh
asks for the sudo password of the Pi.

Use it to try a change on the Pi. The image stays the way to make a change last: the next
flash replaces what this script installs. Sub-stages that use pi-gen functions or WORK_DIR
(for example 02-airplay) can only be built into an image.

Example: image/push.py <user>@<host> 04-api --restart streamy-api
"""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import build

REMOTE_DIR = ".cache/streamy-push"  # in the home folder of the SSH user, not in a shared folder
_STEP = re.compile(r"^(\d\d)-(packages|run\.sh|run-chroot\.sh)$")
_STEP_ORDER = {"packages": 0, "run.sh": 1, "run-chroot.sh": 2}


class PushError(Exception):
    pass


def remote_script(substage: Path, restart: list[str]) -> str:
    """Return the bash script that applies the sub-stage on the Pi from the sub-stage folder."""
    steps = []
    for path in substage.iterdir():
        match = _STEP.match(path.name)
        if match:
            steps.append((match.group(1), _STEP_ORDER[match.group(2)], path))
    lines = ["set -euo pipefail", 'cd "$(dirname "$0")"']
    for _, kind, path in sorted(steps):
        text = path.read_text()
        if kind == 0:
            packages = text.split()
            lines.append("apt-get install -y --no-install-recommends " + shlex.join(packages))
            continue
        if "on_chroot" in text or "WORK_DIR" in text:
            raise PushError(f"{path.name} needs pi-gen (on_chroot or WORK_DIR). Build an image.")
        if kind == 1:
            lines.append(f"ROOTFS_DIR=/ bash -e {shlex.quote(path.name)}")
        else:
            lines.append(f"bash {shlex.quote(path.name)} < /dev/null")
    lines.append("systemctl daemon-reload")
    lines.extend(f"systemctl restart {shlex.quote(unit)}" for unit in restart)
    return "\n".join(lines) + "\n"


def push(host: str, name: str, restart: list[str], ssh_options: list[str]) -> None:
    ssh = ["ssh", *ssh_options, host]
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage-streamy"
        build.copy_stage(stage)
        substage = stage / name
        if not substage.is_dir():
            raise PushError(f"no sub-stage {name} in stage-streamy")
        remote_path = f"{REMOTE_DIR}/{name}"
        (substage / "push-apply.sh").write_text(remote_script(substage, restart))
        print(f"Copy {name} to {host}")
        tar = subprocess.Popen(["tar", "-C", str(stage), "-cz", name], stdout=subprocess.PIPE)
        subprocess.run([*ssh, f"rm -rf {REMOTE_DIR} && mkdir -p {REMOTE_DIR} && tar -xz -C {REMOTE_DIR}"],
                       stdin=tar.stdout, check=True)
        tar.stdout.close()
        if tar.wait() != 0:
            raise PushError("tar failed")
    print(f"Apply {name} on {host} with sudo")
    subprocess.run(["ssh", "-t", *ssh_options, host, f"sudo bash {remote_path}/push-apply.sh"], check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("host", help="SSH destination, for example <user>@<host>")
    parser.add_argument("substage", help="sub-stage folder in stage-streamy, for example 04-api")
    parser.add_argument("--restart", action="append", default=[], metavar="UNIT",
                        help="systemd unit to restart after the scripts (can be given more than once)")
    parser.add_argument("--ssh-option", action="append", default=[], metavar="OPTION",
                        help="extra ssh argument, for example -oUserKnownHostsFile=<file>")
    args = parser.parse_args(argv)
    try:
        push(args.host, args.substage, args.restart, args.ssh_option)
    except (PushError, subprocess.CalledProcessError) as error:
        print(f"push failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
