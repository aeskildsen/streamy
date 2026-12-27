Real command output captured from streamy. Network names, device names, IP addresses and MAC addresses are replaced with placeholders.

- `iw-link-disconnected.txt` is the message that iw prints when wlan0 has no connection.
- `dbus-remotecontrol-*.json` is the output of `busctl --system --json=short call org.gnome.ShairportSync /org/gnome/ShairportSync org.freedesktop.DBus.Properties GetAll s org.gnome.ShairportSync.RemoteControl`. The idle file has the values that streamy gave for each property with no session.
