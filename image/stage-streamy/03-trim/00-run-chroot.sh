#!/bin/bash
# Remove the parts of Raspberry Pi OS Lite that streamy does not use: build tools and kernel
# headers (nothing compiles on the Pi, and the headers make each kernel update larger), firmware
# for Wi-Fi chips other than the Broadcom chip of the Pi 3B+, the EEPROM tools (only the Pi 4 and
# 5 have an EEPROM), Raspberry Pi Connect, Bluetooth, udisks2 and cloud-init.
#
# pi-gen gives this script to bash in the chroot on stdin. All the work is in main, so that bash
# reads the full script before it runs a command that can read stdin.

# Packages to purge, if installed. The headers of each kernel version are added below.
PURGE=(
	build-essential gcc g++ cpp make gdb dpkg-dev
	man-db manpages manpages-dev
	firmware-atheros firmware-libertas firmware-mediatek firmware-realtek
	rpi-eeprom rpi-connect-lite
	bluez bluez-firmware pi-bluetooth
	udisks2 cloud-init
)

# Packages that streamy needs. They are marked as installed by hand, so that autoremove keeps
# them, and the build stops if one of them is missing after the purge. Only packages that are
# installed before this sub-stage: overlayroot comes later, in 06-readonly.
KEEP=(
	linux-image-rpi-v8 raspi-firmware initramfs-tools firmware-brcm80211
	network-manager wpasupplicant iw openssh-server avahi-daemon systemd-timesyncd
	alsa-utils raspi-utils-core python3 curl sudo apt
	parted e2fsprogs util-linux
)

# Timers and services that have no work on streamy. apt-daily does nothing with the default
# APT::Periodic settings, and streamy-update installs the updates. e2scrub works only on LVM.
MASK=(apt-daily.timer apt-daily-upgrade.timer e2scrub_all.timer e2scrub_reap.service)

main() {
	set -euo pipefail

	local installed=() pkg
	mapfile -t installed < <(dpkg-query -W -f='${db:Status-Status} ${Package}\n' \
		| awk -v want=" ${PURGE[*]} " '$1 == "installed" && (index(want, " " $2 " ") || $2 ~ /^linux-headers-/) {print $2}')

	for pkg in "${KEEP[@]}"; do
		if [ "$(dpkg-query -W -f='${db:Status-Status}' "${pkg}" 2>/dev/null)" != installed ]; then
			echo "error: ${pkg} is not installed before the trim" >&2
			return 1
		fi
	done
	apt-mark manual "${KEEP[@]}" > /dev/null

	if [ "${#installed[@]}" -gt 0 ]; then
		echo "Trim: ${installed[*]}"
		apt-get purge -y --autoremove "${installed[@]}" < /dev/null
	else
		echo "Trim: nothing to remove"
	fi

	for pkg in "${KEEP[@]}"; do
		if [ "$(dpkg-query -W -f='${db:Status-Status}' "${pkg}" 2>/dev/null)" != installed ]; then
			echo "error: the trim removed ${pkg}" >&2
			return 1
		fi
	done

	# shairport-sync and nqptp are built from source, so dpkg does not know their libraries.
	local bin missing
	for bin in /usr/local/bin/shairport-sync /usr/local/bin/nqptp; do
		missing="$(ldd "${bin}" | grep 'not found' || true)"
		if [ -n "${missing}" ]; then
			echo "error: ${bin} lost libraries in the trim: ${missing}" >&2
			return 1
		fi
	done

	systemctl mask "${MASK[@]}"
}

main
