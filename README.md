# streamy

A Raspberry Pi 3B+ with a HiFiBerry DAC+ as a plain, reliable audio receiver for a home stereo.

The SD card image is Raspberry Pi OS Lite (64-bit), built with [pi-gen](https://github.com/RPi-Distro/pi-gen) and set up from a local `.env` file.

## Build an image

Needs Linux with Python 3.11 or later, podman or Docker, `sudo`, and aarch64 emulation through binfmt_misc (or a static `qemu-aarch64` that the build container can register).

```sh
cp .env.example .env   # then set the values
./image/build.py
```

The script asks for the sudo password, because pi-gen runs a privileged container. The script prints the path of the image, in `image/.build/out/`. It holds the Wi-Fi password: keep it private.

After one full build, `./image/build.py --quick` builds only the streamy stage again, on top of the Lite system of that full build. A quick build takes minutes instead of the long emulated full build. Do a full build again when the pinned pi-gen commit or `.env` changes the Lite stages (user, locale, SSH key).

The build compiles shairport-sync and nqptp only when necessary. A quick build uses the result of the last compile from a cache, if the pinned versions, the configure options, the Debian release, the architecture and the build script (`image/stage-streamy/02-airplay/00-run-chroot.sh`) are the same. The build log tells `AirPlay cache: hit` or `AirPlay cache: miss`, and the reason for a miss. A full build always compiles. To compile again without a full build, delete the cache before a quick build:

```sh
sudo podman run --rm --volumes-from streamy-pigen pi-gen rm -rf /pi-gen/work/streamy/cache
```

The image has only the kernel of the Pi 3B+ (`rpi-v8`). The build removes the Raspberry Pi 5 kernel (`rpi-2712`), so the image does not boot on a Pi 5.

The build keeps a root container named `streamy-pigen` with its work volumes, several GB. To remove it: `sudo podman rm -v streamy-pigen`.

Write it to an SD card with Raspberry Pi Imager ("Use custom"), or with `xzcat <image> | sudo dd of=/dev/<card> bs=4M conv=fsync`.

## First boot and the card layout

The first boot of a new card makes the partitions, then restarts once by itself. Give it a few minutes before you look for it on the network.

| Partition | Size | Mounted at | Content |
|---|---|---|---|
| 1 `bootfs` | 512 MiB | `/boot/firmware` (read-only) | Firmware, kernel, `cmdline.txt` |
| 2 `rootfs` | 5 GiB | `/` (read-only, see below) | The system |
| 3 `streamy-data` | the rest of the card | `/data` (writable) | The journal (`/data/journal`, mounted at `/var/log/journal`) and the update state |

Use a card of 8 GB or larger. On a card with less than 1 GiB after root, root fills the card and there is no data partition. The Pi then works, but its journal is in RAM only.

The first boot runs writable: it grows root, makes the SSH host keys and keeps the machine ID. Then it turns the read-only root on and restarts. The partition step runs only on the boot with `resize` in `cmdline.txt`, and the first boot removes that word.

## Read-only root

From the second boot, `/` is read-only: all changes to it go to RAM ([overlayroot](https://launchpad.net/cloud-initramfs-tools)), and a reboot removes them. A power cut cannot damage the system. The SD card under the overlay is at `/media/root-ro`, read-only. `/data` and the journal stay writable, so the logs of earlier boots are kept (`journalctl -b -1`).

To make a change that lasts, turn the read-only root off for one boot:

```sh
sudo streamy-overlay off    # takes effect at the next boot
sudo reboot
# make the change, then:
sudo streamy-overlay on
sudo reboot
```

`sudo streamy-overlay status` shows the state now and at the next boot. The command changes only `overlayroot=tmpfs:recurse=0` in `/boot/firmware/cmdline.txt`.

To change a file on the card without a reboot, `sudo overlayroot-chroot` opens a shell on the card with write access, and makes it read-only again when the shell ends.

Swap is compressed RAM (zram) only, because a swap file on `/` would also be in RAM.

## Updates

The Pi installs Debian and Raspberry Pi OS updates by itself, about once a month. Every night at 02:30 (with up to 15 minutes of random delay), `streamy-update check` starts the update cycle if all these are true:

- the last successful update was 30 days ago or more,
- the clock is synchronised,
- no music plays (`GET /api/airplay`),
- the read-only root is on. A Pi with the read-only root turned off by hand is left alone.

The cycle turns the read-only root off and restarts. At that boot it installs the updates, turns the read-only root on, and restarts again. It turns the read-only root on also when the update fails. If an update stops (for example after a power cut), the next boot tries again, up to 3 times. A night that is skipped or that fails tries again the next night. The cycle needs DNS and internet access for up to about 30 minutes: change the time in `image/stage-streamy/07-update/files/streamy-update-check.timer` to fit the maintenance times of your network.

```sh
sudo streamy-update start     # update now: turns the read-only root off and restarts
sudo streamy-update status    # last attempt, last success and result
journalctl -u streamy-update-apply -b -1   # log of the last update, after its restart
```

shairport-sync and nqptp are built from pinned sources, not installed from apt. They change only with a new pin and a new image.

## Try a change on a running Pi

`image/push.py` copies one sub-stage of `stage-streamy` to a running streamy and runs its scripts there with sudo, in the pi-gen order. This is faster than a new image. The next flash replaces what it installs, so build an image to make a change last. With the read-only root on, the change goes to RAM and the next reboot removes it. Turn the read-only root off first to keep the change on the card.

```sh
image/push.py <user>@<host> 04-api --restart streamy-api
```

Sub-stages that use pi-gen functions or `WORK_DIR`, such as `02-airplay`, can only be built into an image.

## Device API

A small HTTP service on port 8080, with no authentication. Use it only on a trusted network.

| Request | Result |
|---|---|
| `GET /api/state` | Uptime, load, CPU temperature, power and throttling, Wi-Fi link, service states, disk space (root, data, RAM overlay), read-only root now and at the next boot, last update, versions |
| `GET /api/hardware` | Board model, sound cards, DAC mixer |
| `GET /api/airplay` | Playing or not, sender name and IP, track, AirPlay volume |
| `POST /api/reboot` | `202 Accepted`, then a reboot |
| `POST /api/shutdown` | `202 Accepted`, then a power-off |

If one source of `/api/state` or `/api/hardware` fails, that part shows `{"error": ...}` and the other parts still show.

## Home Assistant

[docs/home-assistant.md](docs/home-assistant.md) has a Home Assistant package for the device API: state as entities, reboot and shutdown as actions, and example cards.

## Tests

The tests cover the `.env` parsing, the checks and the pi-gen config of the build script, the script of `push.py`, and the decisions of `streamy-update`. They need only Python and bash:

```sh
python3 -m unittest discover -s image
```

The tests of the device API cover its parsers and its HTTP layer, with fake data sources and commands. They need only Python:

```sh
cd api && python3 -m unittest discover -s tests -t .
```

## Licence

MIT
