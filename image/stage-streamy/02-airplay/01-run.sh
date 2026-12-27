#!/bin/bash -e

# After a compile, 00-run-chroot.sh writes a new cache entry. Replace the old entry with it.
cache="${WORK_DIR}/cache/airplay"
work="${ROOTFS_DIR}/var/cache/streamy-airplay"
if [ -d "${work}/new" ]; then
	mkdir -p "$(dirname "${cache}")"
	rm -rf "${cache}.tmp"
	cp -a "${work}/new" "${cache}.tmp"
	rm -rf "${cache}"
	mv "${cache}.tmp" "${cache}"
	echo "AirPlay cache: saved a new entry in ${cache}"
fi
rm -rf "${work}"

# Replace the default config that "make install" wrote.
install -m 644 files/shairport-sync.conf "${ROOTFS_DIR}/etc/shairport-sync.conf"
