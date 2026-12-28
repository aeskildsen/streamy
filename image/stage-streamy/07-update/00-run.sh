#!/bin/bash -e
# Install the update cycle: the streamy-update tool, the nightly check and the service that
# installs the updates at the boot after the check.

install -D -m 755 files/streamy_update.py "${ROOTFS_DIR}/usr/local/sbin/streamy-update"
for unit in streamy-update-check.service streamy-update-check.timer streamy-update-apply.service; do
	install -m 644 "files/${unit}" "${ROOTFS_DIR}/etc/systemd/system/${unit}"
done
