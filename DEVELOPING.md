# Developing streamy

How the image is built and tested, and how the parts on the Pi work. The [README](README.md) has install and use.

## Layout

| Folder | Content |
|---|---|
| `image/` | `build.py` (the image build), `push.py` (try a sub-stage on a running Pi), `qemu_test.py` (boot test), and their tests |
| `image/stage-streamy/` | The pi-gen stage that makes a Lite image into streamy, one sub-stage for each part |
| `api/` | The device API (Python, standard library only) and its tests |
| `docs/` | Client configuration, such as the Home Assistant package |

## Builds

`./image/build.py` makes a full build: pi-gen builds the Lite stages and `stage-streamy` under aarch64 emulation, in a container. It takes about 30 minutes.

After one full build, `./image/build.py --quick` builds only `stage-streamy` again, on top of the Lite system of that full build. A quick build takes minutes. Do a full build again when the pinned pi-gen commit or `.env` changes the Lite stages (user, locale, SSH key).

The build compiles shairport-sync and nqptp only when necessary. A quick build uses the result of the last compile from a cache, if the pinned versions, the configure options, the Debian release, the architecture and the build script (`image/stage-streamy/02-airplay/00-run-chroot.sh`) are the same. The build log tells `AirPlay cache: hit` or `AirPlay cache: miss`, and the reason for a miss. A full build always compiles. To compile again without a full build, delete the cache before a quick build:

```sh
sudo podman run --rm --volumes-from streamy-pigen pi-gen rm -rf /pi-gen/work/streamy/cache
```

The image has only the kernel of the Pi 3B+ (`rpi-v8`). The build removes the Raspberry Pi 5 kernel (`rpi-2712`), so the image does not boot on a Pi 5.

The build keeps a root container named `streamy-pigen` with its work volumes, several GB. To remove it: `sudo podman rm -v streamy-pigen`.

## First boot and the card layout

The first boot of a new card makes the partitions in the initramfs (`05-partition`), then restarts once by itself.

| Partition | Size | Mounted at | Content |
|---|---|---|---|
| 1 `bootfs` | 512 MiB | `/boot/firmware` (read-only) | Firmware, kernel, `cmdline.txt` |
| 2 `rootfs` | 5 GiB | `/` (read-only) | The system |
| 3 `streamy-data` | the rest of the card | `/data` (writable) | The journal (`/data/journal`, mounted at `/var/log/journal`) and the update state |

On a card with less than 1 GiB after root, root fills the card and there is no data partition. The Pi then works, but its journal is in RAM only.

The first boot runs writable: it grows root, makes the SSH host keys and keeps the machine ID. Then it turns the read-only root on and restarts. The partition step runs only on the boot with `resize` in `cmdline.txt`, and the first boot removes that word.

## Read-only root

From the second boot, `/` is an [overlayroot](https://launchpad.net/cloud-initramfs-tools) with its writes in RAM. The SD card under the overlay is at `/media/root-ro`, read-only. `streamy-overlay on|off|status` changes only `overlayroot=tmpfs:recurse=0` in `/boot/firmware/cmdline.txt`.

To change a file on the card without a reboot, `sudo overlayroot-chroot` opens a shell on the card with write access, and makes it read-only again when the shell ends.

Swap is compressed RAM (zram) only, because a swap file on `/` would also be in RAM. `systemd-remount-fs` is skipped while the overlay is on, because it cannot remount an overlay.

## Trim, shell and firewall

`03-trim` purges what streamy does not use (build tools, kernel headers, firmware for other Wi-Fi chips, the EEPROM tools, Raspberry Pi Connect, Bluetooth, udisks2, cloud-init), masks timers with no work, and turns off camera and display detection and Bluetooth in `config.txt`. It marks the packages that streamy needs as installed by hand, so that autoremove keeps them, and stops the build if one of them is gone or if shairport-sync or nqptp lost a library.

`08-access` sets the login shell from `STREAMY_SHELL`, and writes `/etc/nftables.conf` from `STREAMY_ADMIN_NETS`: SSH and the API accept only those sources and loopback, and all other traffic is allowed, because AirPlay 2 uses ports that the kernel picks for each session. A file in `/etc/nftables.d` can add a source, for example `add element inet streamy admin4 { 192.168.1.10 }`. With a wrong network in `.env`, SSH is closed: connect a keyboard and a display, or flash again.

## Update cycle

`streamy-update check` runs every night at 02:30, with up to 15 minutes of random delay. It starts the cycle only if the last successful update was 30 days ago or more, the clock is synchronised, no music plays (`GET /api/airplay`), and the read-only root is on. A Pi with the read-only root turned off by hand is left alone.

The cycle writes a marker to the boot partition, turns the read-only root off and restarts. At that boot, `streamy-update-apply.service` installs the updates, turns the read-only root on (also when the update fails), removes the marker and restarts again. If an update stops (for example after a power cut), the next boot tries again, up to 3 times. A night that is skipped or that fails tries again the next night. The state is in `/data/streamy/update.json`, and the log of the last update is in `journalctl -u streamy-update-apply -b -1`.

The cycle needs DNS and internet access for up to about 30 minutes. To fit the maintenance times of your network, change the time in `image/stage-streamy/07-update/files/streamy-update-check.timer`.

## Try a change on a running Pi

`image/push.py` copies one sub-stage of `stage-streamy` to a running streamy and runs its scripts there with sudo, in the pi-gen order. This is faster than a new image. The next flash replaces what it installs, so build an image to make a change last. With the read-only root on, the change goes to RAM and the next reboot removes it. Turn the read-only root off first to keep the change on the card.

```sh
image/push.py <user>@<host> 04-api --restart streamy-api
```

Sub-stages that use pi-gen functions or `WORK_DIR`, such as `02-airplay`, can only be built into an image.

## Tests

The tests of the image tools cover the `.env` parsing, the checks and the pi-gen config of the build script, the script of `push.py`, the decisions of `streamy-update` and the helpers of the QEMU test. The tests of the device API cover its parsers and its HTTP layer, with fake data sources and commands. They need only Python and bash:

```sh
python3 -m unittest discover -s image
cd api && python3 -m unittest discover -s tests -t .
```

A stage script that installs or compiles can be tried natively in a `debian:trixie` container with host networking, before a slow emulated build.

### Test a built image in QEMU

`image/qemu_test.py` boots a built image in QEMU's `raspi3b` machine as if it was flashed to an 8 GiB card, and checks it through four boots: the first boot makes the partitions and restarts into the read-only root; the read-only boot; a forced update cycle; the read-only boot after it. It works on a copy of the image and removes the copy at the end. A run takes about 15 to 25 minutes. It needs `.env` (for the user name and the SSH key), and `qemu-system-aarch64`, `sfdisk`, `mtools` and `e2fsprogs`:

```sh
image/qemu_test.py image/.build/out/image_<date>-streamy.img.xz
```

The emulation is not a real Pi: there is no Wi-Fi, no sound card and no EEPROM, and a reboot does not restart the machine, so the test stops QEMU and starts it again. The test gives QEMU's kernel command line itself, because QEMU does not read `cmdline.txt`; it copies the boot-dependent words (`resize`, `overlayroot=`) from the card's `cmdline.txt`.
