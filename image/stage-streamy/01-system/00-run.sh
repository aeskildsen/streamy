#!/bin/bash -e

# ENABLE_CLOUD_INIT=0 makes pi-gen skip only its cloud-init files.
# The package stays installed and runs at first boot. This file stops it.
touch "${ROOTFS_DIR}/etc/cloud/cloud-init.disabled"

# With Wi-Fi power saving on, the Pi can miss requests from the network, such as AirPlay requests.
install -m 644 files/wifi-powersave.conf "${ROOTFS_DIR}/etc/NetworkManager/conf.d/streamy-wifi-powersave.conf"

# Make the HiFiBerry DAC+ the only sound card: no onboard audio and no HDMI audio.
config="${ROOTFS_DIR}/boot/firmware/config.txt"
sed -i 's/^dtparam=audio=on$/dtparam=audio=off/' "${config}"
sed -i 's/^dtoverlay=vc4-kms-v3d$/dtoverlay=vc4-kms-v3d,noaudio/' "${config}"
if ! grep -q '^dtoverlay=hifiberry-dacplus$' "${config}"; then
	printf '\n[all]\ndtoverlay=hifiberry-dacplus\n' >> "${config}"
fi
# Stop the build if the stock config.txt changed and a line above did not match.
grep -q '^dtparam=audio=off$' "${config}"
grep -q '^dtoverlay=vc4-kms-v3d,noaudio$' "${config}"
