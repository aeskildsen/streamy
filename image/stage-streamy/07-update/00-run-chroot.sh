#!/bin/bash
# Enable the nightly check and the service that applies the updates.
#
# pi-gen gives this script to bash in the chroot on stdin. All the work is in main, so that bash
# reads the full script before it runs a command that can read stdin.

main() {
	set -euo pipefail
	systemctl enable streamy-update-check.timer streamy-update-apply.service
}

main
