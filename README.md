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

## Try a change on a running Pi

`image/push.py` copies one sub-stage of `stage-streamy` to a running streamy and runs its scripts there with sudo, in the pi-gen order. This is faster than a new image. The next flash replaces what it installs, so build an image to make a change last.

```sh
image/push.py <user>@<host> 04-api --restart streamy-api
```

Sub-stages that use pi-gen functions or `WORK_DIR`, such as `02-airplay`, can only be built into an image.

## Device API

A small HTTP service on port 8080, with no authentication. Use it only on a trusted network.

| Request | Result |
|---|---|
| `GET /api/state` | Uptime, load, CPU temperature, power and throttling, Wi-Fi link, service states, disk space, versions |
| `GET /api/hardware` | Board model, sound cards, DAC mixer |
| `GET /api/airplay` | Playing or not, sender name and IP, track, AirPlay volume |
| `POST /api/reboot` | `202 Accepted`, then a reboot |
| `POST /api/shutdown` | `202 Accepted`, then a power-off |

If one source of `/api/state` or `/api/hardware` fails, that part shows `{"error": ...}` and the other parts still show.

## Tests

The tests cover the `.env` parsing, the checks and the pi-gen config of the build script. They need only Python and bash:

```sh
python3 -m unittest discover -s image
```

The tests of the device API cover its parsers and its HTTP layer, with fake data sources and commands. They need only Python:

```sh
cd api && python3 -m unittest discover -s tests -t .
```

## Licence

MIT
