#!/bin/bash -e
# Add the Wi-Fi network from .env as a NetworkManager connection.
# pi-gen has no setting for the network name and password.
# "nmcli --offline" writes the keyfile without a running NetworkManager and escapes the values correctly.

conn_file=/etc/NetworkManager/system-connections/streamy-wifi.nmconnection
printf -v ssid '%q' "${WIFI_SSID}"
printf -v psk '%q' "${WIFI_PASSWORD}"

on_chroot <<EOC
nmcli --offline connection add type wifi con-name streamy-wifi \
	ssid ${ssid} \
	wifi-sec.key-mgmt wpa-psk wifi-sec.psk ${psk} \
	connection.autoconnect yes > ${conn_file}
chmod 600 ${conn_file}
chown root:root ${conn_file}
EOC
