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

## Tests

The tests cover the `.env` parsing, the checks and the pi-gen config of the build script. They need only Python and bash:

```sh
python3 -m unittest discover -s image
```

## Licence

MIT
