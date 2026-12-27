"""The AirPlay session, from the native D-Bus interface of shairport-sync."""

import json
from collections.abc import Callable

GET_ALL = [
    "busctl", "--system", "--json=short", "call", "org.gnome.ShairportSync",
    "/org/gnome/ShairportSync", "org.freedesktop.DBus.Properties", "GetAll", "s",
    "org.gnome.ShairportSync.RemoteControl",
]


def read_session(run: Callable[[list[str]], str]) -> dict:
    """Read the session. run executes one command and returns its output."""
    return parse_session(run(GET_ALL))


def parse_session(text: str) -> dict:
    """Parse the busctl JSON output of GetAll on org.gnome.ShairportSync.RemoteControl."""
    props = {name: value["data"] for name, value in json.loads(text)["data"][0].items()}
    state = props.get("PlayerState", "")
    # With no session, Client is empty and AirplayVolume is 0, which is not a real volume.
    connected = bool(props.get("Client"))
    meta = {name: value["data"] for name, value in props.get("Metadata", {}).items()}
    track = None
    if meta.get("xesam:title"):
        length = meta.get("mpris:length")  # microseconds
        track = {
            "title": meta["xesam:title"],
            "artist": ", ".join(meta.get("xesam:artist", [])) or None,
            "album": meta.get("xesam:album") or None,
            "length_seconds": round(length / 1_000_000, 1) if length else None,
        }
    return {
        "playing": state == "Playing",
        "player_state": state,
        "sender": {"name": props.get("ClientName") or None, "ip": props["Client"]} if connected else None,
        "track": track,
        "airplay_volume_db": round(props["AirplayVolume"], 2) if connected else None,
    }
