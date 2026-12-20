#!/usr/bin/env python3
"""Record from the INMP441, show the level, and play the clip back.

L/R pin 9 GND, WS GPIO19 pin 35, SCK GPIO18 pin 12.
GND pin 6, VDD 3.3 V pin 1, SD GPIO20 pin 38.
"""

from __future__ import annotations

import array
import math
import subprocess
import tempfile
from pathlib import Path

import audio

RECORD_SECONDS = 4
# Speech should move the 24-bit peak well above the noise floor.
HEARD_PEAK = 50_000
PLAYBACK_GAIN = 8


def test_microphone(capture: str | None = None, playback: str | None = None) -> bool:
    if capture is None or playback is None:
        if not audio.ready():
            return False
        audio.print_cards()
        if capture is None:
            capture = audio.find_device("arecord")
        if playback is None:
            playback = audio.find_device("aplay")
        if capture is None:
            print("No I2S capture device. Enable the overlay, then reboot.")
            audio.print_overlay_help()
            return False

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
        print("Microphone: no speaker device, so the clip was not played back.")
        return True

    with tempfile.TemporaryDirectory() as tmp:
        heard_path = Path(tmp) / "mic-playback.wav"
        write_playback(heard_path, left)
        print("Microphone: playing the recording on the speaker.")
        played = audio.run(["aplay", "-D", playback, "-q", str(heard_path)])
    if played.returncode != 0:
        print("Microphone: captured audio, but playback of that clip failed.")
        print(played.stderr.strip() or played.stdout.strip())
        return False
    print("Microphone: playback finished.")
    return True


def record_left_channel(capture: str) -> list[int] | None:
    frames_per_read = audio.RATE // 4
    bytes_per_read = frames_per_read * audio.CHANNELS * audio.SAMPLE_WIDTH
    reads = RECORD_SECONDS * 4
    command = [
        "arecord",
        "-D",
        capture,
        "-q",
        "-c",
        str(audio.CHANNELS),
        "-r",
        str(audio.RATE),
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
    return [sample >> audio.MIC_SHIFT for sample in samples[0 :: audio.CHANNELS]]


def print_level(chunk: list[int]) -> None:
    if not chunk:
        print("Microphone: |")
        return
    peak = max(abs(sample) for sample in chunk)
    width = 24
    filled = min(width, int(width * peak / 400_000))
    bar = "#" * filled + "-" * (width - filled)
    print(f"Microphone: |{bar}| {peak}")


def write_playback(path: Path, left: list[int]) -> None:
    samples = array.array("i")
    for sample in left:
        boosted = max(-8_388_607, min(8_388_607, sample * PLAYBACK_GAIN))
        packed = boosted << audio.MIC_SHIFT
        samples.append(packed)
        samples.append(packed)
    audio.write_s32(path, samples)


def main() -> int:
    return 0 if test_microphone() else 1


if __name__ == "__main__":
    raise SystemExit(main())
