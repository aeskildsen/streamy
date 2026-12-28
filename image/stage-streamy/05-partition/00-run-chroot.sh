#!/bin/bash
# Turn off resize_early from raspberrypi-sys-mods, because streamy_partition makes the layout on
# the first boot. dpkg-divert keeps it off when the package is upgraded. Then build the initramfs
# again with the new script and hook.
#
# pi-gen gives this script to bash in the chroot on stdin. All the work is in main, so that bash
# reads the full script before it runs a command that can read stdin.

main() {
	set -euo pipefail
	local script=/usr/share/initramfs-tools/scripts/local-premount/resize_early
	dpkg-divert --local --rename --divert /usr/share/initramfs-tools/resize_early.streamy-diverted \
		--add "${script}"
	if [ -e "${script}" ]; then
		echo "error: ${script} is still there" >&2
		return 1
	fi
	update-initramfs -u -k all
}

main
