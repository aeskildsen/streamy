#!/bin/bash -e
# Install the device API, its systemd unit, and the polkit rule that lets it reboot and power off.
# build.py copies the API package from api/streamy_api in the repository into files/.

dest="${ROOTFS_DIR}/opt/streamy-api"
rm -rf "${dest}"
install -d -m 755 "${dest}"
cp -r files/streamy_api "${dest}/"
find "${dest}" -type d -exec chmod 755 {} +
find "${dest}" -type f -exec chmod 644 {} +

install -m 644 files/streamy-api.service "${ROOTFS_DIR}/etc/systemd/system/streamy-api.service"

# polkitd makes this folder. Stop the build if it is not there, because then the rule has no effect.
test -d "${ROOTFS_DIR}/etc/polkit-1/rules.d"
install -m 644 files/50-streamy-api.rules "${ROOTFS_DIR}/etc/polkit-1/rules.d/50-streamy-api.rules"
