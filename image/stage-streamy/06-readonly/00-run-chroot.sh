#!/bin/bash
# Enable the first-boot service, and build the initramfs again with the overlayroot script.
#
# pi-gen gives this script to bash in the chroot on stdin. All the work is in main, so that bash
# reads the full script before it runs a command that can read stdin.

main() {
	set -euo pipefail
	systemctl enable streamy-readonly-first-boot.service
	update-initramfs -u -k all
}

main
