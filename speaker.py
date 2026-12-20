#!/usr/bin/env python3
"""Play the startup tune on the MAX98357A.

BCLK GPIO18 pin 12, LRC GPIO19 pin 35, DIN GPIO21 pin 40.
VIN is 5 V. GAIN and SD stay unconnected if the board plays that way.
"""

from __future__ import annotations

import array
import math
import tempfile
from pathlib import Path

import audio

# C5, E5, G5, C6. Same ready theme as SpeechDevice, with a short gap after each note.
STARTUP_TUNE = ((523, 180), (659, 180), (784, 180), (1047, 360))
NOTE_GAP_MS = 40
AMPLITUDE = 8_000_000


# Short answers after a wake word. Distinct so the two words sound different.
TESTING_CHIME = ((659, 140), (659, 140), (880, 220))
RECORD_START_CHIME = ((784, 120), (1047, 180))
RECORD_END_CHIME = ((1047, 120), (784, 180))


def play_startup(device: str | None = None) -> bool:
    if device is None:
        if not audio.ready():
            return False
        audio.print_cards()
        device = audio.find_device("aplay")
        if device is None:
            print("No I2S playback device. Enable the overlay, then reboot.")
            audio.print_overlay_help()
            return False

    print()
    print("=== Speaker test ===")
    print(f"Speaker: playing the startup tune on {device}")
    print("You should hear four rising notes from the MAX98357A.")
    with tempfile.TemporaryDirectory() as tmp:
        tune_path = Path(tmp) / "startup.wav"
        write_tune(tune_path, STARTUP_TUNE)
        result = audio.run(["aplay", "-D", device, "-q", str(tune_path)])
    if result.returncode != 0:
        print("Speaker: playback failed.")
        print(result.stderr.strip() or result.stdout.strip())
        print("Check VIN 5V, GND, BCLK GPIO18, LRC GPIO19, DIN GPIO21, and the speaker leads.")
        return False
    print("Speaker: startup tune finished.")
    return True


def play_phrase(device: str, notes: tuple[tuple[int, int], ...], label: str) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "phrase.wav"
        write_tune(path, notes)
        result = audio.run(["aplay", "-D", device, "-q", str(path)])
    if result.returncode != 0:
        print(f"Speaker: {label} failed.")
        print(result.stderr.strip() or result.stdout.strip())
        return False
    return True


def write_tune(path: Path, notes: tuple[tuple[int, int], ...]) -> None:
    samples = array.array("i")
    for freq_hz, duration_ms in notes:
        append_tone(samples, freq_hz, duration_ms)
        append_tone(samples, 0, NOTE_GAP_MS)
    audio.write_s32(path, samples)


def append_tone(samples: array.array, freq_hz: int, duration_ms: int) -> None:
    frames = audio.RATE * duration_ms // 1000
    fade_frames = min(400, max(1, frames // 4))
    for i in range(frames):
        if freq_hz == 0:
            value = 0
        else:
            fade = min(1.0, i / fade_frames, (frames - i) / fade_frames)
            value = int(AMPLITUDE * fade * math.sin(2 * math.pi * freq_hz * i / audio.RATE))
        samples.append(value)
        samples.append(value)


def main() -> int:
    return 0 if play_startup() else 1


if __name__ == "__main__":
    raise SystemExit(main())
