#!/bin/bash
# Build shairport-sync with AirPlay 2, and its timing daemon nqptp, from pinned upstream releases.
# Debian's shairport-sync package supports only classic AirPlay, and Debian has no nqptp.
# Build steps and configure options: shairport-sync BUILD.md and the nqptp README.
# The native D-Bus interface gives the sender and the track to the device API.
#
# The compile takes minutes under emulation, so a cache keeps its result between builds.
# 00-run.sh copies the cache entry into ${work}/cached before this script, and 01-run.sh
# saves ${work}/new as the new cache entry after it. This script uses the cache entry only
# if its key is the key of this build. Both paths install the same archive.
#
# pi-gen gives this script to bash in the chroot on stdin. All the work is in main, so that bash
# reads the full script before it runs a command that can read stdin.

main() {
	set -euo pipefail

	local sps_tag=5.9 sps_commit=43e54632377e80e9486aa09a9cadcc057bf50c3e
	local nqptp_tag=1.2.9 nqptp_commit=ab8fb67483411640fd7f1e193889482f2421c37c
	local sps_configure=(--sysconfdir=/etc --with-alsa --with-soxr --with-avahi --with-ssl=openssl
		--with-systemd-startup --with-airplay-2 --with-dbus-interface)
	local nqptp_configure=(--with-systemd-startup)

	local work=/var/cache/streamy-airplay
	local script_hash key
	script_hash="$(cat "${work}/script.sha256")"
	key="$(printf '%s\n' \
		"shairport-sync ${sps_tag} ${sps_commit} ${sps_configure[*]}" \
		"nqptp ${nqptp_tag} ${nqptp_commit} ${nqptp_configure[*]}" \
		"release $(sed -n 's/^VERSION_CODENAME=//p' /etc/os-release)" \
		"arch $(dpkg --print-architecture)" \
		"script ${script_hash}")"

	# "make install" of shairport-sync also adds this user, but not on a cache hit.
	getent group shairport-sync > /dev/null || groupadd -r shairport-sync
	getent passwd shairport-sync > /dev/null \
		|| useradd -r -M -g shairport-sync -s /usr/sbin/nologin -G audio shairport-sync

	if [ -f "${work}/cached/key" ] && [ "$(cat "${work}/cached/key")" = "${key}" ]; then
		echo "AirPlay cache: hit. Install the cached shairport-sync and nqptp. No compile."
		local runtime
		mapfile -t runtime < "${work}/cached/packages"
		apt-get -o Acquire::Retries=3 install -y --no-install-recommends "${runtime[@]}" < /dev/null
		install_archive "${work}/cached/airplay.tar.gz"
	else
		if [ -f "${work}/cached/key" ]; then
			echo "AirPlay cache: miss. The key changed (< cache, > this build). Compile shairport-sync and nqptp."
			diff "${work}/cached/key" - <<< "${key}" || true
		else
			echo "AirPlay cache: miss. No cache entry. Compile shairport-sync and nqptp."
		fi
		mkdir -p "${work}/new"
		compile "${work}/new/airplay.tar.gz" "${work}/new/packages"
		echo "${key}" > "${work}/new/key"
	fi

	systemctl enable nqptp.service shairport-sync.service
	apt-get clean

	# Keep the ldd output in a variable: with pipefail, "ldd | grep -q" can hide a match,
	# because grep stops early and ldd then fails on the closed pipe.
	local bins=(/usr/local/bin/shairport-sync /usr/local/bin/nqptp) libs
	libs="$(ldd "${bins[@]}")"
	if grep -q 'not found' <<< "${libs}"; then
		echo "error: a shared library is missing after the build tools were removed" >&2
		echo "${libs}" >&2
		return 1
	fi
	shairport-sync -V
}

# Compile and install both programs. Write the installed files to the archive, and the
# packages of the shared libraries that the programs use to the package list.
# Uses the pins and configure options of main.
compile() {
	local archive="$1" packages="$2"
	local build_deps=(
		build-essential git autoconf automake libtool pkgconf systemd-dev
		libpopt-dev libconfig-dev libasound2-dev libavahi-client-dev libssl-dev libsoxr-dev
		libplist-dev libsodium-dev uuid-dev libgcrypt-dev xxd libplist-utils
		libavutil-dev libavcodec-dev libavformat-dev libglib2.0-dev
	)

	local before src dest
	before="$(mktemp)"
	src="$(mktemp -d)"
	dest="${src}/dest"
	dpkg-query -W -f='${Package}\n' | LC_ALL=C sort > "${before}"

	apt-get -o Acquire::Retries=3 install -y --no-install-recommends "${build_deps[@]}" < /dev/null

	fetch "https://github.com/mikebrady/nqptp.git" "${nqptp_tag}" "${nqptp_commit}" "${src}/nqptp"
	(
		cd "${src}/nqptp"
		autoreconf -fi
		./configure "${nqptp_configure[@]}"
		make -j"$(nproc)"
		make install DESTDIR="${dest}"
	) < /dev/null

	fetch "https://github.com/mikebrady/shairport-sync.git" "${sps_tag}" "${sps_commit}" "${src}/shairport-sync"
	(
		cd "${src}/shairport-sync"
		autoreconf -fi
		./configure "${sps_configure[@]}"
		make -j"$(nproc)"
		make install DESTDIR="${dest}"
	) < /dev/null

	# Archive the top-level entries, not ".": an entry for "." would change the mode of /.
	(cd "${dest}" && tar --numeric-owner -czf "${archive}" -- *)
	install_archive "${archive}"

	# Keep the packages of the shared libraries that the two programs use. Remove the build tools.
	local bins=(/usr/local/bin/shairport-sync /usr/local/bin/nqptp)
	ldd "${bins[@]}" | awk '$2 == "=>" && $3 ~ /^\// {print $3}' | xargs -r realpath \
		| xargs -r dpkg -S | cut -d: -f1 | LC_ALL=C sort -u > "${packages}"
	dpkg-query -W -f='${Package}\n' | LC_ALL=C sort | comm -13 "${before}" - | xargs -r apt-mark auto > /dev/null
	xargs -r apt-mark manual < "${packages}" > /dev/null
	apt-get autoremove --purge -y < /dev/null
	rm -rf "${src}" "${before}"
}

# Do not change the existing directories, and keep directory symlinks such as /lib.
install_archive() {
	tar -xzf "$1" -C / --no-overwrite-dir --keep-directory-symlink
}

# Clone one tag, and stop if the tag does not point to the expected commit.
fetch() {
	local url="$1" tag="$2" commit="$3" dir="$4"
	git clone --quiet --depth 1 --branch "${tag}" "${url}" "${dir}" < /dev/null
	if [ "$(git -C "${dir}" rev-parse HEAD)" != "${commit}" ]; then
		echo "error: ${url} tag ${tag} is not commit ${commit}" >&2
		return 1
	fi
}

main
