#!/bin/bash
# Remove the Raspberry Pi 5 kernel (rpi-2712). The Pi 3B+ boots the rpi-v8 kernel (kernel8.img).
# Without the 2712 kernel, export-image makes only one initramfs, which takes minutes under emulation.
# The raspi-firmware kernel hook removes kernel_2712.img and initramfs_2712 from /boot/firmware.
#
# pi-gen gives this script to bash in the chroot on stdin. All the work is in main, so that bash
# reads the full script before it runs a command that can read stdin.

main() {
	set -euo pipefail

	# The metapackages, and the packages of each kernel version, have names that end in -rpi-2712.
	local pi5
	mapfile -t pi5 < <(dpkg-query -W -f='${db:Status-Status} ${Package}\n' \
		| awk '$1 == "installed" && $2 ~ /-rpi-2712$/ {print $2}')
	if [ "${#pi5[@]}" -gt 0 ]; then
		echo "Remove the Raspberry Pi 5 kernel: ${pi5[*]}"
		# Stop if apt would also remove a package that does not end in -rpi-2712.
		local other
		other="$(apt-get -s purge "${pi5[@]}" < /dev/null \
			| awk '$1 == "Purg" && $2 !~ /-rpi-2712(:[a-z0-9]+)?$/ {print $2}')"
		if [ -n "${other}" ]; then
			echo "error: removing the Raspberry Pi 5 kernel would also remove: ${other}" >&2
			return 1
		fi
		apt-get purge -y "${pi5[@]}" < /dev/null
		apt-get autoremove --purge -y < /dev/null
	else
		echo "No Raspberry Pi 5 kernel packages are installed"
	fi

	# Stop the build if the removal took the kernel of the Pi 3B+ with it.
	if [ "$(dpkg-query -W -f='${db:Status-Status}' linux-image-rpi-v8 2>/dev/null)" != installed ]; then
		echo "error: linux-image-rpi-v8 is not installed" >&2
		return 1
	fi
	if ! compgen -G '/boot/vmlinuz-*-rpi-v8' > /dev/null || [ ! -f /boot/firmware/kernel8.img ]; then
		echo "error: the rpi-v8 kernel is missing in /boot or /boot/firmware" >&2
		return 1
	fi
	if compgen -G '/boot/vmlinuz-*-rpi-2712' > /dev/null; then
		echo "error: a Raspberry Pi 5 kernel is still in /boot" >&2
		return 1
	fi
}

main
