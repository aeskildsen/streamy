#!/usr/bin/env python3
"""Build the streamy SD card image with pi-gen in a container.

Reads the .env file at the repository root, writes pi-gen's config, and runs
pi-gen's build-docker.sh. pi-gen runs the container as root through sudo, so
the build asks for the sudo password.

A full build builds all pi-gen stages and keeps the build container, so that a
later quick build (--quick) can build only stage-streamy again, on top of the
stage2 (Lite) root file system of that full build.

Needs Python 3.11 or later and only the standard library.
"""

from __future__ import annotations

import argparse
import contextlib
import ipaddress
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
from pathlib import Path

# pi-gen has no releases. Pin one commit of its arm64 branch so that builds repeat.
PI_GEN_REPO = "https://github.com/RPi-Distro/pi-gen.git"
PI_GEN_BRANCH = "arm64"
PI_GEN_COMMIT = "ac7da68984dee90bee0e581a3dd2af067ec824bd"

IMAGE_DIR = Path(__file__).resolve().parent
REPO_DIR = IMAGE_DIR.parent
BUILD_DIR = IMAGE_DIR / ".build"
PI_GEN_DIR = BUILD_DIR / "pi-gen"
CONFIG_FILE = BUILD_DIR / "config"
OUT_DIR = BUILD_DIR / "out"

REQUIRED = (
    "STREAMY_HOSTNAME", "STREAMY_USER", "STREAMY_PASSWORD", "STREAMY_SSH_PUBKEY",
    "WIFI_COUNTRY", "WIFI_SSID", "WIFI_PASSWORD",
    "LOCALE", "KEYMAP", "KEYBOARD_LAYOUT", "TIMEZONE",
)
# Optional settings. STREAMY_SHELL: the login shell of the user, "bash" (the default) or "fish".
# STREAMY_ADMIN_NETS: networks or addresses, separated by spaces or commas. When set, SSH and the
# device API answer only these sources. Empty: no firewall.
SHELLS = ("", "bash", "fish")
OPTIONAL = ("STREAMY_SHELL", "STREAMY_ADMIN_NETS")

# Settings that must not keep the value from .env.example.
SECRETS = ("STREAMY_PASSWORD", "STREAMY_SSH_PUBKEY", "WIFI_SSID", "WIFI_PASSWORD")


class BuildError(Exception):
    pass


def parse_env(text: str) -> dict[str, str]:
    """Parse KEY=VALUE lines. The file is data: it is not run as shell code.

    A value can have single or double quotes, with shell quoting rules.
    Comments must be on their own line.
    """
    env: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key):
            raise BuildError(f".env line {number}: expected KEY=VALUE")
        try:
            parts = shlex.split(value)
        except ValueError as err:
            raise BuildError(f".env line {number}: {err}") from None
        if len(parts) > 1:
            raise BuildError(f".env line {number}: put quotes around a value with spaces")
        env[key] = parts[0] if parts else ""
    return env


def admin_nets(text: str) -> tuple[list[str], list[str]]:
    """Return the IPv4 and IPv6 networks in STREAMY_ADMIN_NETS, with the host bits cleared."""
    v4: list[str] = []
    v6: list[str] = []
    for item in re.split(r"[\s,]+", text.strip()):
        if not item:
            continue
        try:
            net = ipaddress.ip_network(item, strict=False)
        except ValueError:
            raise BuildError(f"STREAMY_ADMIN_NETS: not an address or network: {item}") from None
        (v4 if net.version == 4 else v6).append(str(net))
    return v4, v6


def validate(env: dict[str, str]) -> None:
    missing = [key for key in REQUIRED if not env.get(key)]
    if missing:
        raise BuildError(f"not set in .env: {', '.join(missing)}")
    # An image with an example secret boots, but cannot join the network or accept the SSH key.
    example = parse_env((REPO_DIR / ".env.example").read_text())
    unchanged = [key for key in SECRETS if env[key] == example.get(key)]
    if unchanged:
        raise BuildError(f"still the example value in .env: {', '.join(unchanged)}")
    if not re.fullmatch(r"[a-z][-a-z0-9_]*", env["STREAMY_USER"]):
        raise BuildError("STREAMY_USER must be a valid Linux user name")
    if not re.fullmatch(r"[a-zA-Z0-9]([-a-zA-Z0-9]{0,61}[a-zA-Z0-9])?", env["STREAMY_HOSTNAME"]):
        raise BuildError("STREAMY_HOSTNAME is not a valid host name")
    if not 8 <= len(env["WIFI_PASSWORD"]) <= 63:
        raise BuildError("WIFI_PASSWORD must have 8 to 63 characters")
    if not re.match(r"(ssh-|ecdsa-|sk-)", env["STREAMY_SSH_PUBKEY"]):
        raise BuildError("STREAMY_SSH_PUBKEY does not look like an SSH public key")
    if env.get("STREAMY_SHELL", "") not in SHELLS:
        raise BuildError("STREAMY_SHELL must be bash or fish")
    admin_nets(env.get("STREAMY_ADMIN_NETS", ""))


def pi_gen_config(env: dict[str, str]) -> str:
    """Return pi-gen's config file. pi-gen sources it with bash."""
    settings = {
        "IMG_NAME": "streamy",
        # CLEAN=1 deletes the root file system of each stage that runs, so that
        # stage-streamy always starts again from a copy of stage2.
        "CLEAN": "1",
        "STAGE_LIST": "stage0 stage1 stage2 stage-streamy",
        "DEPLOY_COMPRESSION": "xz",
        "ENABLE_CLOUD_INIT": "0",
        "TARGET_HOSTNAME": env["STREAMY_HOSTNAME"],
        "FIRST_USER_NAME": env["STREAMY_USER"],
        "FIRST_USER_PASS": env["STREAMY_PASSWORD"],
        # Without this, the first boot can ask for a new user on the console.
        "DISABLE_FIRST_BOOT_USER_RENAME": "1",
        "ENABLE_SSH": "1",
        "PUBKEY_SSH_FIRST_USER": env["STREAMY_SSH_PUBKEY"],
        "PUBKEY_ONLY_SSH": "1",
        "WPA_COUNTRY": env["WIFI_COUNTRY"],
        "LOCALE_DEFAULT": env["LOCALE"],
        "KEYBOARD_KEYMAP": env["KEYMAP"],
        "KEYBOARD_LAYOUT": env["KEYBOARD_LAYOUT"],
        "TIMEZONE_DEFAULT": env["TIMEZONE"],
    }
    v4, v6 = admin_nets(env.get("STREAMY_ADMIN_NETS", ""))
    # pi-gen exports only its own variables. The stage scripts read these.
    stage_settings = {
        "WIFI_SSID": env["WIFI_SSID"],
        "WIFI_PASSWORD": env["WIFI_PASSWORD"],
        "STREAMY_SHELL": env.get("STREAMY_SHELL", ""),
        "STREAMY_ADMIN_NETS4": ", ".join(v4),
        "STREAMY_ADMIN_NETS6": ", ".join(v6),
    }
    lines = [f"{key}={shlex.quote(value)}" for key, value in settings.items()]
    lines += [f"export {key}={shlex.quote(value)}" for key, value in stage_settings.items()]
    return "\n".join(lines) + "\n"


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kwargs)


def copy_stage(dest: Path) -> None:
    """Copy stage-streamy to dest, with the files that come from other folders of the repository."""
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(IMAGE_DIR / "stage-streamy", dest)
    # The device API is outside the image folder. Copy it into the sub-stage that installs it.
    shutil.copytree(REPO_DIR / "api" / "streamy_api", dest / "04-api" / "files" / "streamy_api",
                    ignore=shutil.ignore_patterns("__pycache__"))


def prepare_pi_gen(quick: bool) -> None:
    if not (PI_GEN_DIR / ".git").is_dir():
        run(["git", "clone", "--quiet", "--branch", PI_GEN_BRANCH, PI_GEN_REPO, str(PI_GEN_DIR)])
    has_commit = subprocess.run(
        ["git", "-C", str(PI_GEN_DIR), "cat-file", "-e", f"{PI_GEN_COMMIT}^{{commit}}"],
        capture_output=True,
    ).returncode == 0
    if not has_commit:
        run(["git", "-C", str(PI_GEN_DIR), "fetch", "--quiet", "origin", PI_GEN_BRANCH])
    run(["git", "-C", str(PI_GEN_DIR), "checkout", "--quiet", "--force", "--detach", PI_GEN_COMMIT])

    # The Dockerfile copies the pi-gen tree into the container, so the stage must be inside it.
    copy_stage(PI_GEN_DIR / "stage-streamy")
    # Export only the streamy image, not the plain Lite image of stage2.
    (PI_GEN_DIR / "stage2" / "SKIP_IMAGES").touch()
    # A SKIP file makes pi-gen keep the root file system of that stage from the last build.
    for name in ("stage0", "stage1", "stage2"):
        skip = PI_GEN_DIR / name / "SKIP"
        if quick:
            skip.touch()
        else:
            skip.unlink(missing_ok=True)


def write_config(env: dict[str, str]) -> None:
    # The config holds the passwords: only the owner can read it.
    CONFIG_FILE.unlink(missing_ok=True)
    fd = os.open(CONFIG_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(pi_gen_config(env))


@contextlib.contextmanager
def sudo_session(refresh_seconds: int = 60):
    """Ask for the sudo password once, and keep the sudo session valid until the block ends.

    build-docker.sh runs sudo again when it copies the image out of the container,
    after a long build without input. Without a refresh, the session can expire and
    the copy fails.
    """
    run(["sudo", "-v"])
    stop = threading.Event()

    def refresh() -> None:
        while not stop.wait(refresh_seconds):
            subprocess.run(["sudo", "-n", "-v"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    thread = threading.Thread(target=refresh, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


def container_exists(docker: str, name: str) -> bool:
    result = run(["sudo", docker, "ps", "-a", "--filter", f"name=^{name}$", "-q"],
                 capture_output=True, text=True)
    return bool(result.stdout.strip())


def build(quick: bool, env: dict[str, str]) -> Path:
    docker = os.environ.get("DOCKER", "podman")
    container = os.environ.get("CONTAINER_NAME", "streamy-pigen")

    BUILD_DIR.mkdir(exist_ok=True)
    prepare_pi_gen(quick)
    write_config(env)

    # Use host networking for the build. A container network does not always reach
    # the host's DNS server (for example a Tailscale resolver), and apt then fails.
    # The container is privileged, so host networking gives it no extra access.
    # build-docker.sh has no option for the network of its image build. Build the
    # image here first, so that its own build uses the cached package layer.
    run(["sudo", docker, "build", "--network=host",
         "--build-arg", "BASE_IMAGE=docker.io/debian:trixie", "-t", "pi-gen", str(PI_GEN_DIR)])

    # The work of a build is in the volumes of the container. Keep the container,
    # so that a quick build can continue on its volumes.
    child_env = dict(os.environ,
                     DOCKER=docker,
                     CONTAINER_NAME=container,
                     PRESERVE_CONTAINER="1",
                     PIGEN_DOCKER_OPTS=os.environ.get("PIGEN_DOCKER_OPTS", "--network=host"),
                     GIT_HASH=PI_GEN_COMMIT)
    if container_exists(docker, container):
        if quick:
            child_env["CONTINUE"] = "1"
        else:
            print(f"Removing the build container of the last build: {container}")
            run(["sudo", docker, "rm", "-v", container], stdout=subprocess.DEVNULL)
    elif quick:
        raise BuildError(f"no build container {container}. Run a full build first.")

    # build-docker.sh unpacks the output in its working directory. Docker's tar has a
    # deploy/ folder and podman's tar does not, and the script then writes its log to
    # deploy/. Run it in an empty folder with a deploy/ folder, so that both work.
    shutil.rmtree(OUT_DIR, ignore_errors=True)
    (OUT_DIR / "deploy").mkdir(parents=True)
    run([str(PI_GEN_DIR / "build-docker.sh"), "-c", str(CONFIG_FILE)], cwd=OUT_DIR, env=child_env)

    images = sorted(OUT_DIR.rglob("*.img.xz"), key=lambda p: p.stat().st_mtime)
    if not images:
        raise BuildError(f"the build finished, but no image is in {OUT_DIR}")
    return images[-1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true",
                        help="build only stage-streamy again, on top of the last full build")
    parser.add_argument("--env", type=Path, default=REPO_DIR / ".env",
                        help="settings file (default: .env at the repository root)")
    args = parser.parse_args(argv)

    try:
        if not args.env.is_file():
            raise BuildError(f"{args.env} not found. Copy .env.example to .env and set the values.")
        env = parse_env(args.env.read_text())
        validate(env)
        with sudo_session():
            image = build(args.quick, env)
    except BuildError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as err:
        print(f"error: command failed with exit status {err.returncode}: {shlex.join(err.cmd)}",
              file=sys.stderr)
        return 1

    print(f"\nImage: {image}")
    print("The image holds the Wi-Fi password. Do not put it in a synced or shared folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
