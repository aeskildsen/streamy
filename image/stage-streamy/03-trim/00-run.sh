#!/bin/bash -e
config="${ROOTFS_DIR}/boot/firmware/config.txt"
# streamy has no camera and no display, so the firmware does not have to look for them
# (Raspberry Pi white paper RP-010196, "Optimising boot time").
sed -i 's/^camera_auto_detect=1$/camera_auto_detect=0/; s/^display_auto_detect=1$/display_auto_detect=0/' "${config}"
# Turn Bluetooth off in the firmware. The kernel then does not look for the Bluetooth chip.
if ! grep -q '^dtoverlay=disable-bt$' "${config}"; then
	printf 'dtoverlay=disable-bt\n' >> "${config}"
fi
# Stop the build if the stock config.txt changed and a line above did not match.
grep -q '^camera_auto_detect=0$' "${config}"
grep -q '^display_auto_detect=0$' "${config}"
