#!/bin/bash
# Add the service user of the device API and enable its unit.
# The user is in the audio group for the DAC mixer, and in the video group for vcgencmd.
#
# pi-gen gives this script to bash in the chroot on stdin. All the work is in main, so that bash
# reads the full script before it runs a command.

main() {
	set -euo pipefail
	getent passwd streamy-api > /dev/null \
		|| useradd --system --user-group --no-create-home --home-dir /nonexistent \
			--shell /usr/sbin/nologin --groups audio,video streamy-api
	systemctl enable streamy-api.service
}

main
