"""Shared I2S helpers for the MAX98357A and INMP441."""

from __future__ import annotations

import array
import shutil
import subprocess
import sys
import wave
from pathlib import Path

RATE = 48_000
CHANNELS = 2
SAMPLE_WIDTH = 4  # S32_LE
# INMP441 samples sit in the top of a 32-bit slot. Shift back to 24-bit.
MIC_SHIFT = 8


def ready() -> bool:
    if sys.platform != "linux":
        print("Run this on the Raspberry Pi.")
        return False
    missing = [name for name in ("aplay", "arecord") if shutil.which(name) is None]
    if missing:
        print("Install alsa-utils: sudo apt-get install -y alsa-utils")
        return False
    return True


def find_device(command: str) -> str | None:
    listing = run([command, "-l"])
    if listing.returncode != 0:
        print(listing.stderr.strip() or listing.stdout.strip())
        return None

    chosen = None
    for line in listing.stdout.splitlines():
        lower = line.lower()
        if not line.startswith("card "):
            continue
        if any(token in lower for token in ("hdmi", "headphones", "bcm2835")):
            continue
        card = card_number(line)
        device = device_number(line)
        if card is None or device is None:
            continue
        name = f"plughw:{card},{device}"
        print(f"{command}: using {name}  ({line.strip()})")
        chosen = name
        if any(token in lower for token in ("voice", "googlevoice", "i2s", "max98357", "inmp441")):
            return name
    return chosen


def print_cards() -> None:
    print("Playback devices:")
    print(run(["aplay", "-l"]).stdout.strip() or "(none)")
    print()
    print("Capture devices:")
    print(run(["arecord", "-l"]).stdout.strip() or "(none)")
    print()


def print_overlay_help() -> None:
    print()
    print("On the Pi, add these lines to /boot/firmware/config.txt, then reboot:")
    print("  dtparam=i2s=on")
    print("  dtoverlay=googlevoicehat-soundcard")


def write_s32(path: Path, samples: array.array) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(CHANNELS)
        wav.setsampwidth(SAMPLE_WIDTH)
        wav.setframerate(RATE)
        wav.writeframes(samples.tobytes())


def card_number(line: str) -> int | None:
    try:
        return int(line.split("card ", 1)[1].split(":", 1)[0])
    except (IndexError, ValueError):
        return None


def device_number(line: str) -> int | None:
    try:
        return int(line.split("device ", 1)[1].split(":", 1)[0])
    except (IndexError, ValueError):
        return None


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, capture_output=True, text=True)
