#!/usr/bin/env python3
"""Play a tone on the MAX98357A, then record and play back the INMP441.

The Pi I2S pins are fixed:
  GPIO18 pin 12  BCLK / SCK   shared
  GPIO19 pin 35  LRC / WS     shared
  GPIO20 pin 38  mic SD       INMP441 data into the Pi
  GPIO21 pin 40  amp DIN      Pi data into the MAX98357A

INMP441, looking at the labelled face:
  L/R pin 9 GND, WS pin 35, SCK pin 12
  GND pin 6, VDD pin 1 3.3 V, SD pin 38

Needs Raspberry Pi OS with I2S on and the googlevoicehat-soundcard overlay.
Uses only the standard library plus aplay and arecord.
"""

from __future__ import annotations

import argparse
import array
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

RATE = 48_000
CHANNELS = 2
SAMPLE_WIDTH = 4  # S32_LE
TONE_HZ = 440
TONE_SECONDS = 1.2
RECORD_SECONDS = 4
# INMP441 samples sit in the top of a 32-bit slot. Shift back to 24-bit.
MIC_SHIFT = 8
# Speech should move the 24-bit peak well above the noise floor.
HEARD_PEAK = 50_000
PLAYBACK_GAIN = 8


def main() -> int:
    parser = argparse.ArgumentParser(description="Test the I2S amp and microphone.")
    parser.add_argument("--speaker-only", action="store_true", help="Play the tone and stop.")
    parser.add_argument("--mic-only", action="store_true", help="Record, report, and play back.")
    args = parser.parse_args()

    if sys.platform != "linux":
        print("Run this on the Raspberry Pi.")
        return 1

    missing = [name for name in ("aplay", "arecord") if shutil.which(name) is None]
    if missing:
        print("Install alsa-utils: sudo apt-get install -y alsa-utils")
        return 1

    print_cards()
    playback = find_device("aplay")
    capture = find_device("arecord")

    if playback is None and not args.mic_only:
        print("No I2S playback device. Enable the overlay, then reboot.")
        print_overlay_help()
        return 1
    if capture is None and not args.speaker_only:
        print("No I2S capture device. Enable the overlay, then reboot.")
        print_overlay_help()
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if not args.mic_only:
            if not test_speaker(playback, folder / "tone.wav"):
                return 1
        if not args.speaker_only:
            if not test_microphone(capture, playback, folder):
                return 1

    print("Done.")
    return 0


def test_speaker(device: str, tone_path: Path) -> bool:
    print()
    print("=== Speaker test ===")
    print(f"Speaker: playing a {TONE_HZ} Hz tone on {device}")
    print("You should hear a short beep from the MAX98357A.")
    write_tone(tone_path)
    result = run(["aplay", "-D", device, "-q", str(tone_path)])
    if result.returncode != 0:
        print("Speaker: playback failed.")
        print(result.stderr.strip() or result.stdout.strip())
        print("Check VIN 5V, GND, BCLK GPIO18, LRC GPIO19, DIN GPIO21, and the speaker leads.")
        return False
    print("Speaker: tone finished.")
    return True


def test_microphone(capture: str, playback: str | None, folder: Path) -> bool:
    heard_path = folder / "mic-playback.wav"
    print()
    print("=== Microphone test ===")
    print(f"Microphone: recording {RECORD_SECONDS} seconds on {capture}")
    print("Speak toward the INMP441. The bar should move when you talk.")
    left = record_left_channel(capture)
    if left is None:
        return False
    if not left:
        print("Microphone: the recording was empty.")
        return False

    peak = max(abs(sample) for sample in left)
    rms = math.sqrt(sum(sample * sample for sample in left) / len(left))
    print(f"Microphone: peak {peak}  rms {rms:.0f}")

    if peak < HEARD_PEAK:
        print("Microphone: the clip is nearly silent.")
        print("Check SD on GPIO20 pin 38, L/R on GND pin 9, and VDD on 3.3V pin 1.")
        return False

    print("Microphone: sound was captured.")
    if playback is None:
        return True

    write_playback(heard_path, left)
    print("Microphone: playing the recording on the speaker.")
    played = run(["aplay", "-D", playback, "-q", str(heard_path)])
    if played.returncode != 0:
        print("Microphone: captured audio, but playback of that clip failed.")
        print(played.stderr.strip() or played.stdout.strip())
        return False
    print("Microphone: playback finished.")
    return True


def record_left_channel(capture: str) -> list[int] | None:
    frames_per_read = RATE // 4
    bytes_per_read = frames_per_read * CHANNELS * SAMPLE_WIDTH
    reads = RECORD_SECONDS * 4
    command = [
        "arecord",
        "-D",
        capture,
        "-q",
        "-c",
        str(CHANNELS),
        "-r",
        str(RATE),
        "-f",
        "S32_LE",
        "-t",
        "raw",
    ]
    recorder = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    left: list[int] = []
    try:
        assert recorder.stdout is not None
        for _ in range(reads):
            data = recorder.stdout.read(bytes_per_read)
            if len(data) < bytes_per_read:
                err = ""
                if recorder.stderr is not None:
                    err = recorder.stderr.read().decode("utf-8", "replace").strip()
                print("Microphone: recording failed.")
                if err:
                    print(err)
                print("Check VDD 3.3V pin 1, GND, L/R to GND pin 9, SCK GPIO18, WS GPIO19, SD GPIO20.")
                return None
            chunk = left_from_raw(data)
            left.extend(chunk)
            print_level(chunk)
    finally:
        recorder.terminate()
        try:
            recorder.wait(timeout=2)
        except subprocess.TimeoutExpired:
            recorder.kill()
    return left


def left_from_raw(data: bytes) -> list[int]:
    samples = array.array("i")
    samples.frombytes(data)
    return [sample >> MIC_SHIFT for sample in samples[0::CHANNELS]]


def print_level(chunk: list[int]) -> None:
    if not chunk:
        print("Microphone: |")
        return
    peak = max(abs(sample) for sample in chunk)
    width = 24
    filled = min(width, int(width * peak / 400_000))
    bar = "#" * filled + "-" * (width - filled)
    print(f"Microphone: |{bar}| {peak}")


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


def write_tone(path: Path) -> None:
    frames = int(RATE * TONE_SECONDS)
    amplitude = 8_000_000  # quiet enough for a first beep, loud enough to hear
    samples = array.array("i")
    for i in range(frames):
        fade = min(1.0, i / 800, (frames - i) / 800)
        value = int(amplitude * fade * math.sin(2 * math.pi * TONE_HZ * i / RATE))
        samples.append(value)
        samples.append(value)
    write_s32(path, samples)


def write_playback(path: Path, left: list[int]) -> None:
    samples = array.array("i")
    for sample in left:
        boosted = max(-8_388_607, min(8_388_607, sample * PLAYBACK_GAIN))
        packed = boosted << MIC_SHIFT
        samples.append(packed)
        samples.append(packed)
    write_s32(path, samples)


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


if __name__ == "__main__":
    raise SystemExit(main())
