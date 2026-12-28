#!/bin/bash -e
# Install the read-only root: the overlay tool, the first-boot service that turns it on, and the
# settings that the overlay needs. Make the boot partition read-only.

install -D -m 755 files/streamy-overlay "${ROOTFS_DIR}/usr/local/sbin/streamy-overlay"
install -D -m 644 files/streamy-readonly-first-boot.service \
	"${ROOTFS_DIR}/etc/systemd/system/streamy-readonly-first-boot.service"
install -D -m 644 files/remount-fs-overlayroot.conf \
	"${ROOTFS_DIR}/etc/systemd/system/systemd-remount-fs.service.d/overlayroot.conf"
install -D -m 644 files/50-zram-only.conf "${ROOTFS_DIR}/etc/rpi/swap.conf.d/50-zram-only.conf"
install -D -m 644 files/50-streamy-persistent.conf \
	"${ROOTFS_DIR}/etc/systemd/journald.conf.d/50-streamy-persistent.conf"

# The fstab line of the boot partition has the options "defaults". Add "ro".
fstab="${ROOTFS_DIR}/etc/fstab"
sed -i -E 's#^(\S+\s+/boot/firmware\s+vfat\s+)defaults(\s)#\1defaults,ro\2#' "${fstab}"
grep -qE '^\S+\s+/boot/firmware\s+vfat\s+defaults,ro\s' "${fstab}"
