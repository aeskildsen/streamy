#!/bin/bash -e
# Install the first-boot partition script, its initramfs hook, and the mounts of the data partition.
# The mount uses the label, because set_partuuid changes the disk ID on the first boot.

install -D -m 755 files/streamy_partition \
	"${ROOTFS_DIR}/etc/initramfs-tools/scripts/local-premount/streamy_partition"
install -D -m 755 files/streamy_partition_hook "${ROOTFS_DIR}/etc/initramfs-tools/hooks/streamy_partition"
install -d -m 755 "${ROOTFS_DIR}/data"

# nofail: a card without the data partition still boots, with the journal in RAM only.
# The bind mount needs /data/journal, so it depends on the mount of /data.
add() { grep -q "^$1 " "${ROOTFS_DIR}/etc/fstab" || echo "$1  $2" >> "${ROOTFS_DIR}/etc/fstab"; }
add LABEL=streamy-data "/data  ext4  defaults,noatime,nofail,x-systemd.device-timeout=10s  0  2"
add /data/journal "/var/log/journal  none  bind,nofail,x-systemd.requires-mounts-for=/data  0  0"
