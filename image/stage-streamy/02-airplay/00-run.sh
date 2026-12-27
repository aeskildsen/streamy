#!/bin/bash -e
# Give the cache entry of the AirPlay programs to 00-run-chroot.sh. The chroot cannot see WORK_DIR.
# A quick build keeps WORK_DIR, so the cache stays. A full build starts with an empty WORK_DIR.

cache="${WORK_DIR}/cache/airplay"
work="${ROOTFS_DIR}/var/cache/streamy-airplay"

rm -rf "${work}"
mkdir -p "${work}"
# The hash of the build script is part of the cache key. pi-gen gives the script to the chroot on stdin.
sha256sum < 00-run-chroot.sh | cut -d' ' -f1 > "${work}/script.sha256"
if [ -f "${cache}/key" ]; then
	cp -a "${cache}" "${work}/cached"
fi
