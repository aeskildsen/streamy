#!/usr/bin/env python3
"""Boot a built image in QEMU as if it was flashed to a card, and check it.

Four boots, as on a new card:
  1. first boot: the initramfs makes the root and data partitions, and the Pi restarts
     itself into the read-only root;
  2. read-only root: checks, then a forced update cycle (streamy-update start);
  3. the apply boot: the update runs with the overlay off, and the Pi restarts;
  4. read-only again: checks, and the update state must be "ok".

The image is not changed. The test works on a copy in image/.build/qemu, which holds the
Wi-Fi password like the image, and removes the copy at the end unless --keep is given.
The copy gets two test files: a fixed address for the QEMU network card, and sudo with no
password for the user from .env. SSH uses the key from .env, so its private half must be
available to ssh (for example in the agent).

Needs on the PATH: qemu-system-aarch64, sfdisk, mtype (mtools), debugfs and e2fsck
(e2fsprogs). A run takes about 15 to 25 minutes.

Example: image/qemu_test.py image/.build/out/image_<date>-streamy.img.xz
"""

from __future__ import annotations

import argparse
import gzip
import json
import lzma
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import build

WORK_DIR = build.BUILD_DIR / "qemu"
TOOLS = ("qemu-system-aarch64", "sfdisk", "mtype", "debugfs", "e2fsck")
DTB = "bcm2710-rpi-3-b-plus.dtb"

# QEMU only. The PL011 is ttyAMA1 in this machine; with another console name, PID 1 exits.
# The watchdog driver resets the emulated machine. There is no Wi-Fi or Bluetooth chip.
# Without the dwc_otg settings, a storm of USB interrupts makes a boot take 7 to 25 minutes.
QEMU_CMDLINE = (
    "console=ttyAMA1,115200 rootfstype=ext4 fsck.repair=yes rootwait "
    "watchdog_disarm=0 initcall_blacklist=bcm2835_wdt_driver_init "
    "modprobe.blacklist=brcmfmac,brcmutil,hci_uart,btbcm "
    "dwc_otg.fiq_fsm_enable=0 dwc_otg.lpm_enable=0"
)

# NetworkManager gets no DHCP address from QEMU's user network on usb0, so use a fixed one.
NM_CONNECTION = """[connection]
id=qemu-usb0
type=ethernet
interface-name=usb0

[ipv4]
method=manual
address1=10.0.2.15/24,10.0.2.2
dns=10.0.2.3;

[ipv6]
method=ignore
"""

# The emulated Pi has no EEPROM, so this unit always fails in QEMU.
FAILS_IN_QEMU = {"rpi-eeprom-update.service"}

RESTART = "reboot: Restarting system"
ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")  # systemd colours its status lines
POWER_OFF = "Attempted to kill init"  # how a power-off ends in this machine


class TestError(Exception):
    pass


def kernel_cmdline(root_id: str, card_cmdline: str) -> str:
    """Return the QEMU kernel command line for the next boot.

    QEMU does not read cmdline.txt, so the parts of it that change between boots (resize on
    the first boot, the overlay word later) are copied from the card's cmdline.txt.
    """
    words = [w for w in card_cmdline.split() if w == "resize" or w.startswith("overlayroot=")]
    return " ".join([QEMU_CMDLINE, f"root=PARTUUID={root_id}-02", *words])


def root_id(card_cmdline: str) -> str:
    """Return the disk ID in root=PARTUUID=<id>-02 of a cmdline.txt."""
    match = re.search(r"root=PARTUUID=([0-9a-f]{8})-02", card_cmdline)
    if not match:
        raise TestError(f"no root=PARTUUID=<id>-02 in cmdline.txt: {card_cmdline!r}")
    return match.group(1)


def failed_units(systemctl_output: str) -> set[str]:
    """Return the failed units from systemctl --failed --no-legend --plain, minus the QEMU ones."""
    return {line.split()[0] for line in systemctl_output.splitlines() if line.strip()} - FAILS_IN_QEMU


def run(cmd: list[str], **kwargs) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kwargs).stdout


class Card:
    """A copy of the image as an SD card, with the files QEMU needs from its boot partition."""

    def __init__(self, image: Path, size_gib: int, work: Path):
        self.path = work / "card.img"
        self.work = work
        if image.suffix == ".xz":
            with lzma.open(image) as src, open(self.path, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 24)
        else:
            shutil.copyfile(image, self.path)
        # QEMU accepts only an SD card size that is a power of 2.
        with open(self.path, "r+b") as f:
            f.truncate(size_gib << 30)
        parts = json.loads(run(["sfdisk", "-J", str(self.path)]))["partitiontable"]["partitions"]
        self.boot = f"{self.path}@@{parts[0]['start'] * 512}"
        self.root_offset = parts[1]["start"] * 512
        self.kernel = work / "Image"
        kernel = self.read_boot("kernel8.img", binary=True)
        self.kernel.write_bytes(gzip.decompress(kernel) if kernel[:2] == b"\x1f\x8b" else kernel)
        for name in ("initramfs8", DTB):
            (work / name).write_bytes(self.read_boot(name, binary=True))

    def read_boot(self, name: str, binary: bool = False):
        out = subprocess.run(["mtype", "-i", self.boot, f"::{name}"], check=True, capture_output=True).stdout
        return out if binary else out.decode().replace("\r", "")

    def cmdline(self) -> str:
        return self.read_boot("cmdline.txt").strip()

    def has_boot_file(self, name: str) -> bool:
        return subprocess.run(["mtype", "-i", self.boot, f"::{name}"], capture_output=True).returncode == 0

    def add_test_files(self, user: str, firewall: bool) -> None:
        """Write the fixed address, the sudo rule and a firewall source into the root file system."""
        files = {
            "/etc/sudoers.d/99-qemu-test": (f"{user} ALL=(ALL) NOPASSWD: ALL\n", "0100440"),
            "/etc/NetworkManager/system-connections/qemu-usb0.nmconnection": (NM_CONNECTION, "0100600"),
        }
        if firewall:
            # SSH from the host comes from QEMU's gateway address.
            files["/etc/nftables.d/qemu-test.nft"] = ("add element inet streamy admin4 { 10.0.2.2 }\n", "0100644")
        commands = []
        for i, (dest, (text, mode)) in enumerate(files.items()):
            src = self.work / f"testfile{i}"
            src.write_text(text)
            commands += [f"write {src} {dest}", f"set_inode_field {dest} uid 0",
                         f"set_inode_field {dest} gid 0", f"set_inode_field {dest} mode {mode}"]
        (self.work / "debugfs.cmds").write_text("\n".join(commands) + "\n")
        fs = f"{self.path}?offset={self.root_offset}"
        subprocess.run(["e2fsck", "-fy", fs], capture_output=True)
        run(["debugfs", "-w", "-f", str(self.work / "debugfs.cmds"), fs])
        run(["e2fsck", "-fn", fs])


class Machine:
    """One boot of the card in QEMU, with SSH on a local port."""

    def __init__(self, card: Card, name: str, port: int, root: str):
        self.log = card.work / f"{name}.console"
        self.log.write_text("")
        cmd = [
            "qemu-system-aarch64", "-M", "raspi3b", "-m", "1G", "-smp", "4",
            "-kernel", str(card.kernel), "-dtb", str(card.work / DTB),
            "-initrd", str(card.work / "initramfs8"),
            "-append", kernel_cmdline(root, card.cmdline()),
            "-drive", f"file={card.path},if=sd,format=raw",
            "-device", "usb-net,netdev=n0",
            "-netdev", f"user,id=n0,hostfwd=tcp:127.0.0.1:{port}-:22",
            "-display", "none", "-serial", f"file:{self.log}", "-serial", "null", "-monitor", "none",
        ]
        self.name = name
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def wait_for(self, text: str, timeout: int) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if text in ANSI.sub("", self.log.read_text(errors="replace")):
                return
            if self.proc.poll() is not None:
                raise TestError(f"{self.name}: QEMU stopped: {self.proc.stderr.read().decode()}")
            time.sleep(5)
        raise TestError(f"{self.name}: no {text!r} after {timeout} s; see {self.log}")

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()


class Test:
    def __init__(self, args: argparse.Namespace, env: dict[str, str]):
        self.args = args
        self.user = env["STREAMY_USER"]
        self.shell = env.get("STREAMY_SHELL", "") or "bash"
        self.firewall = bool(env.get("STREAMY_ADMIN_NETS", "").strip())
        self.known_hosts = WORK_DIR / "known_hosts"
        self.problems: list[str] = []

    def ssh(self, command: str) -> str:
        cmd = ["ssh", "-p", str(self.args.port), "-o", f"UserKnownHostsFile={self.known_hosts}",
               "-o", "StrictHostKeyChecking=accept-new", "-o", "BatchMode=yes",
               "-o", "ConnectTimeout=10", f"{self.user}@127.0.0.1", "bash -c " + shlex.quote(command)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        return result.stdout + result.stderr

    def wait_ssh(self, vm: Machine, timeout: int) -> None:
        """Wait until SSH answers. The serial console does not always get a login prompt."""
        vm.wait_for("Reached target multi-user.target", timeout)
        end = time.monotonic() + 300
        while time.monotonic() < end:
            if self.ssh("echo up").strip().endswith("up"):
                return
            time.sleep(10)
        raise TestError(f"{vm.name}: no SSH after the boot")

    def expect(self, ok: bool, what: str) -> None:
        print(("  ok    " if ok else "  FAIL  ") + what)
        if not ok:
            self.problems.append(what)

    def check_read_only(self, label: str) -> None:
        status = self.ssh("sudo -n streamy-overlay status")
        self.expect("now: on" in status and "next boot: on" in status, f"{label}: read-only root now and at next boot")
        mounts = self.ssh("findmnt -no SOURCE /data; findmnt -no SOURCE /var/log/journal")
        self.expect("p3" in mounts and "[/journal]" in mounts, f"{label}: /data and the journal mounted")
        self.expect("Read-only" in self.ssh("sudo -n touch /media/root-ro/x 2>&1"), f"{label}: the card under the overlay is read-only")
        services = self.ssh("systemctl is-active shairport-sync nqptp streamy-api").split()
        self.expect(services == ["active"] * 3, f"{label}: shairport-sync, nqptp and streamy-api active")
        failed = failed_units(self.ssh("systemctl --failed --no-legend --plain"))
        self.expect(not failed, f"{label}: no failed units {sorted(failed) or ''}")
        login = self.ssh(f"getent passwd {self.user}").strip().rsplit(":", 1)[-1]
        self.expect(login.endswith("/" + self.shell), f"{label}: login shell {self.shell} ({login})")
        if self.firewall:
            rules = self.ssh("sudo -n nft list chain inet streamy input")
            self.expect("tcp dport { 22, 8080 } drop" in rules, f"{label}: firewall for SSH and the API loaded")
            api = self.ssh("curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/api/airplay")
            self.expect(api == "200", f"{label}: the API answers on loopback ({api})")

    def boot(self, card: Card, name: str, root: str) -> Machine:
        print(f"== {name}")
        return Machine(card, name, self.args.port, root)

    def run(self, image: Path) -> int:
        if WORK_DIR.exists():
            shutil.rmtree(WORK_DIR)
        WORK_DIR.mkdir(parents=True)
        card = Card(image, self.args.card_gib, WORK_DIR)
        card.add_test_files(self.user, self.firewall)
        root = root_id(card.cmdline())
        try:
            vm = self.boot(card, "1-first-boot", root)
            vm.wait_for(RESTART, 1800)
            vm.stop()
            parts = json.loads(run(["sfdisk", "-J", str(card.path)]))["partitiontable"]["partitions"]
            self.expect(len(parts) == 3, f"first boot: three partitions ({len(parts)})")
            self.expect("overlayroot=" in card.cmdline() and "resize" not in card.cmdline().split(),
                        "first boot: overlay on and resize gone in cmdline.txt")
            root = root_id(card.cmdline())  # the first boot gives the card a new disk ID

            vm = self.boot(card, "2-read-only", root)
            self.wait_ssh(vm, 900)
            time.sleep(20)
            self.check_read_only("read-only boot")
            self.ssh("sudo -n touch /streamy-write-test")
            self.ssh("sudo -n streamy-update start")
            vm.wait_for(RESTART, 300)
            vm.stop()
            self.expect(card.has_boot_file("streamy-update"), "update start: marker on the boot partition")
            self.expect("overlayroot=" not in card.cmdline(), "update start: overlay off in cmdline.txt")

            vm = self.boot(card, "3-apply", root)
            vm.wait_for(RESTART, 3600)
            vm.stop()
            self.expect(not card.has_boot_file("streamy-update"), "apply: marker removed")

            vm = self.boot(card, "4-read-only-again", root)
            self.wait_ssh(vm, 900)
            time.sleep(20)
            self.check_read_only("after the update")
            self.expect("No such file" in self.ssh("ls /streamy-write-test 2>&1"), "a write to / did not last")
            state = self.ssh("sudo -n streamy-update status")
            self.expect('"result": "ok"' in state, "update result ok")
            if '"result": "ok"' not in state:
                print(state)
                print(self.ssh("journalctl -b -1 -u streamy-update-apply --no-pager | tail -20"))
            boots = self.ssh("journalctl --list-boots --no-pager | grep -cE '^ *-?[0-9]+ '").strip()
            self.expect(boots == "4", f"journal keeps all four boots ({boots})")
            self.ssh("sudo -n systemctl poweroff")
            vm.wait_for(POWER_OFF, 120)
            vm.stop()
        except TestError as e:
            self.problems.append(str(e))
            print(f"  FAIL  {e}")
        finally:
            subprocess.run(["pkill", "-f", f"file={card.path},if=sd"], capture_output=True)
            if not self.args.keep:
                card.path.unlink(missing_ok=True)
        print("== passed" if not self.problems else f"== {len(self.problems)} problem(s); console logs in {WORK_DIR}")
        return 0 if not self.problems else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("image", type=Path, help="a built .img or .img.xz")
    parser.add_argument("--card-gib", type=int, default=8, choices=(8, 16, 32),
                        help="card size (default 8); a smaller card gets no data partition")
    parser.add_argument("--port", type=int, default=5555, help="local port for SSH (default 5555)")
    parser.add_argument("--keep", action="store_true", help="keep the card copy (it holds the Wi-Fi password)")
    args = parser.parse_args(argv)
    missing = [t for t in TOOLS if not shutil.which(t)]
    if missing:
        print(f"qemu_test: not on the PATH: {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        env = build.parse_env((build.REPO_DIR / ".env").read_text())
    except FileNotFoundError:
        print("qemu_test: no .env in the repository folder", file=sys.stderr)
        return 2
    return Test(args, env).run(args.image)


if __name__ == "__main__":
    sys.exit(main())
