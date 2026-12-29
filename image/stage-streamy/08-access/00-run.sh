#!/bin/bash -e
# The login shell of the user and the firewall, from STREAMY_SHELL and STREAMY_ADMIN_NETS in .env.

if [ "${STREAMY_SHELL:-}" = fish ]; then
	on_chroot <<EOC
apt-get install -y fish < /dev/null
chsh -s /usr/bin/fish ${FIRST_USER_NAME}
EOC
fi

# SSH and the device API answer only the networks in STREAMY_ADMIN_NETS. All other traffic is
# allowed: AirPlay 2 uses ports that the kernel picks for each session. Loopback stays open,
# because streamy-update asks the API on 127.0.0.1. Files in /etc/nftables.d can add sources.
if [ -n "${STREAMY_ADMIN_NETS4:-}${STREAMY_ADMIN_NETS6:-}" ]; then
	elements() { [ -n "$1" ] && printf '\t\telements = { %s }\n' "$1"; true; }
	install -d -m 755 "${ROOTFS_DIR}/etc/nftables.d"
	cat > "${ROOTFS_DIR}/etc/nftables.conf" <<EOF2
#!/usr/sbin/nft -f
# Written by the streamy image build from STREAMY_ADMIN_NETS.
flush ruleset

table inet streamy {
	set admin4 {
		type ipv4_addr
		flags interval
$(elements "${STREAMY_ADMIN_NETS4:-}")
	}
	set admin6 {
		type ipv6_addr
		flags interval
$(elements "${STREAMY_ADMIN_NETS6:-}")
	}
	chain input {
		type filter hook input priority filter; policy accept;
		iif "lo" accept
		tcp dport { 22, 8080 } ip saddr @admin4 accept
		tcp dport { 22, 8080 } ip6 saddr @admin6 accept
		tcp dport { 22, 8080 } drop
	}
}

include "/etc/nftables.d/*.nft"
EOF2
	on_chroot <<EOC
systemctl enable nftables.service
EOC
fi
