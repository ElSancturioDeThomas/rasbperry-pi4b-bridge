#!/usr/bin/env python3
"""Run the speaker test, then the microphone test."""

from __future__ import annotations

import argparse

import audio
import microphone
import speaker


def main() -> int:
    parser = argparse.ArgumentParser(description="Test the I2S amp and microphone.")
    parser.add_argument("--speaker-only", action="store_true", help="Play the startup tune and stop.")
    parser.add_argument("--mic-only", action="store_true", help="Record, report, and play back.")
    args = parser.parse_args()

    if not audio.ready():
        return 1

    audio.print_cards()
    playback = audio.find_device("aplay")
    capture = audio.find_device("arecord")

    if playback is None and not args.mic_only:
        print("No I2S playback device. Enable the overlay, then reboot.")
        audio.print_overlay_help()
        return 1
    if capture is None and not args.speaker_only:
        print("No I2S capture device. Enable the overlay, then reboot.")
        audio.print_overlay_help()
        return 1

    if not args.mic_only:
        if not speaker.play_startup(playback):
            return 1
    if not args.speaker_only:
        if not microphone.test_microphone(capture, playback):
            return 1

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
