# AGENTS.md

Rules for coding agents in this repository. [README.md](README.md) describes streamy for users; [DEVELOPING.md](DEVELOPING.md) has the build, the tests and how the parts work.

## Rules

- This repository is public. Never commit secrets, home paths, host names, user names or LAN addresses. Personal values are in `.env`, which git ignores. Use placeholders such as `<user>@<host>` in examples, and check the diff for personal values before each commit.
- Built images and test cards hold the Wi-Fi password. Keep them under `image/.build/`, which git ignores, and delete test cards after use.
- Own tooling is Python with the standard library only. pi-gen stage scripts stay bash, because they use pi-gen's functions.
- Comments say what the code cannot show: quirks, and why a value is what it is. Put the comment next to the code it explains.

## Test a change

The commands are in [DEVELOPING.md](DEVELOPING.md). Use the fastest check that covers the change: the unit tests; a stage script in a `debian:trixie` container; `image/push.py` on a running Pi; a quick build; and for boot, partitions, the read-only root or the update cycle, `image/qemu_test.py` on the built image, then the real Pi.

## Things that are easy to get wrong

- Never put `rw` on the kernel command line with overlayroot. It makes the card under the overlay writable, and `systemd-remount-fs` still fails. The drop-in in `06-readonly` is the fix.
- Change the overlay only with `streamy-overlay`. `raspi-config`'s overlay commands cannot set `recurse=0`.
- Code in the initramfs runs with BusyBox tools. A program from the full system goes in through the hook with `copy_exec`, under its own name if BusyBox has one with the same name (see `05-partition`).
- A Pi has no clock that runs while it is off, and the read-only root keeps no newer time. Each boot starts at an old time until the network time comes. Do not trust times early in a boot, and wait for `/run/systemd/timesync/synchronized` before anything that needs the right time, such as TLS or apt.
- In Home Assistant templates, `value_json.update` is the `update` method of the dict. Use `value_json['update']`.
