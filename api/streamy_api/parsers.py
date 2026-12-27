"""Parsers for the output of iw, /proc/asound/cards and amixer."""

import re


def parse_iw_link(text: str) -> dict:
    """Parse "iw dev <interface> link"."""
    if not text.startswith("Connected to "):
        return {"connected": False}
    fields = {}
    for line in text.splitlines()[1:]:
        key, sep, value = line.strip().partition(": ")
        if sep:
            fields[key] = value
    return {
        "connected": True,
        "ssid": fields.get("SSID"),
        "frequency_mhz": float(fields["freq"]) if "freq" in fields else None,
        "signal_dbm": int(fields["signal"].split()[0]) if "signal" in fields else None,
        "rx_bitrate_mbps": _bitrate(fields.get("rx bitrate")),
        "tx_bitrate_mbps": _bitrate(fields.get("tx bitrate")),
    }


def _bitrate(value: str | None) -> float | None:
    # For example "175.5 MBit/s VHT-MCS 7 80MHz short GI VHT-NSS 1": the first word is the rate.
    return float(value.split()[0]) if value else None


# A card has two lines: " 0 [id    ]: driver - short name", then the long name.
_CARD = re.compile(r"^\s*(\d+) \[(\S+)\s*\]: (.+?) - (.+)$")


def parse_asound_cards(text: str) -> list[dict]:
    """Parse /proc/asound/cards."""
    cards = []
    for line in text.splitlines():
        match = _CARD.match(line)
        if match:
            index, card_id, driver, name = match.groups()
            cards.append({"index": int(index), "id": card_id, "driver": driver, "name": name})
    return cards


_CONTROL = re.compile(r"^Simple mixer control '([^']+)',\d+$", re.MULTILINE)
_LIMITS = re.compile(r"^\s*Limits: Playback (-?\d+) - (-?\d+)$", re.MULTILINE)
_CHANNEL = re.compile(
    r"^\s*([A-Za-z ]+): Playback (-?\d+) \[(\d+)%\] \[(-?[\d.]+)dB\] \[(on|off)\]$", re.MULTILINE)


def parse_amixer_control(text: str) -> dict:
    """Parse "amixer sget <control>" for a playback control. Raise ValueError for other output."""
    control, limits = _CONTROL.search(text), _LIMITS.search(text)
    if not control or not limits:
        raise ValueError(f"unexpected amixer output: {text!r}")
    return {
        "control": control.group(1),
        "min": int(limits.group(1)),
        "max": int(limits.group(2)),
        "channels": {
            name: {"value": int(value), "percent": int(percent), "db": float(db), "on": state == "on"}
            for name, value, percent, db, state in _CHANNEL.findall(text)
        },
    }
