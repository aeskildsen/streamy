"""Power and throttling status of the Pi, from "vcgencmd get_throttled"."""

import re

# Bit numbers from the Raspberry Pi documentation of vcgencmd get_throttled.
# Bits 0 to 3 show the state now. Bits 16 to 19 show the same conditions since boot.
_FLAGS = {"under_voltage": 0, "frequency_capped": 1, "throttled": 2, "soft_temperature_limit": 3}
_SINCE_BOOT_SHIFT = 16


def decode_throttled(text: str) -> dict:
    """Decode the output of "vcgencmd get_throttled". Raise ValueError for other output."""
    match = re.fullmatch(r"throttled=(0x[0-9a-fA-F]+)", text.strip())
    if not match:
        raise ValueError(f"unexpected get_throttled output: {text!r}")
    value = int(match.group(1), 16)
    return {
        "raw": match.group(1),
        "now": {name: bool(value >> bit & 1) for name, bit in _FLAGS.items()},
        "since_boot": {name: bool(value >> (bit + _SINCE_BOOT_SHIFT) & 1)
                       for name, bit in _FLAGS.items()},
    }
