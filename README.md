# streamy

An AirPlay 2 receiver for a home stereo, on a Raspberry Pi 3B+ with a HiFiBerry DAC+, that keeps working: a power cut cannot damage it, and it installs its own security updates, with no vendor release cycle to wait for.

- **AirPlay 2 from any app.** Any iPhone or Mac sends to it with no pairing, and a new sender can take over.
- **Read-only root.** All changes to the system go to RAM, so a power cut cannot damage it. Logs are kept on a separate data partition.
- **Updates by itself.** About once a month, at night, and only when no music plays.
- **Device API and Home Assistant.** State, reboot and shutdown over HTTP, and a ready Home Assistant package.

The SD card image is Raspberry Pi OS Lite (64-bit), built with [pi-gen](https://github.com/RPi-Distro/pi-gen) from a local `.env` file.

## Install

Needs Linux with Python 3.11 or later, podman or Docker, `sudo`, and aarch64 emulation through binfmt_misc (or a static `qemu-aarch64` that the build container can register). The first build takes about 30 minutes.

```sh
cp .env.example .env   # then set the values: host name, user, SSH key, Wi-Fi
./image/build.py
```

Two settings in `.env` are optional: `STREAMY_SHELL=fish` makes fish the login shell, and `STREAMY_ADMIN_NETS` (for example `192.168.1.0/24`) makes SSH and the device API answer only these networks. AirPlay stays open to all.

The script asks for the sudo password, because pi-gen runs a privileged container. It prints the path of the image, in `image/.build/out/`. The image holds the Wi-Fi password: keep it private.

Write the image to an SD card of 8 GB or larger with Raspberry Pi Imager ("Use custom"), or with `xzcat <image> | sudo dd of=/dev/<card> bs=4M conv=fsync`.

The first boot makes the partitions, sets up the system, turns the read-only root on and restarts once by itself. Give it a few minutes, then log in with the SSH key from `.env`.

## Use

Choose the receiver in the AirPlay menu of any app. Its name is the host name from `.env`.

### Make a change by hand

All changes to `/` go to RAM, and a reboot removes them. To make a change that lasts, turn the read-only root off for one boot:

```sh
sudo streamy-overlay off    # takes effect at the next boot
sudo reboot
# make the change, then:
sudo streamy-overlay on
sudo reboot
```

`sudo streamy-overlay status` shows the state now and at the next boot. `/data` and the journal stay writable, so the logs of earlier boots are kept (`journalctl -b -1`).

### Updates

Every night at 02:30, the Pi checks whether to update. It starts the update cycle when the last successful update was 30 days ago or more, the clock is synchronised, no music plays, and the read-only root is on. The cycle turns the read-only root off, restarts, installs the Debian and Raspberry Pi OS updates, turns the read-only root on and restarts again. It needs internet access for up to about 30 minutes.

```sh
sudo streamy-update status    # last attempt, last success and result
sudo streamy-update start     # update now
```

shairport-sync and nqptp are built from pinned sources, not installed from apt. They change only with a new image.

## Device API

A small HTTP service on port 8080, with no authentication. Use it only on a trusted network, and limit it with `STREAMY_ADMIN_NETS`.

| Request | Result |
|---|---|
| `GET /api/state` | Uptime, load, CPU temperature, power, Wi-Fi, services, disk space, read-only root, last update, versions |
| `GET /api/hardware` | Board model, sound cards, DAC mixer |
| `GET /api/airplay` | Playing or not, sender, track, AirPlay volume |
| `POST /api/reboot` | `202 Accepted`, then a reboot |
| `POST /api/shutdown` | `202 Accepted`, then a power-off |

If one source of `/api/state` or `/api/hardware` fails, that part shows `{"error": ...}` and the other parts still show.

## Documentation

- [docs/home-assistant.md](docs/home-assistant.md): a Home Assistant package for the device API, and example cards.
- [DEVELOPING.md](DEVELOPING.md): quick builds, the card layout, how the read-only root and the update cycle work, trying a change on a running Pi, and the tests.

## Licence

MIT
