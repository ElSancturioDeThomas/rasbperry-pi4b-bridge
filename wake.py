#!/usr/bin/env python3
"""Listen on the INMP441 for the wake words Archimedes and Testing.

The recognizer runs offline with Vosk. The first run downloads the small
English model into models/. Say one of the two words. The speaker answers
with a short chime, then listening continues. Ctrl+C stops.
"""

from __future__ import annotations

import json
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path

import audio
import microphone
import speaker

WAKE_WORDS = ("archimedes", "testing")
GRAMMAR = '["archimedes", "testing", "[unk]"]'
MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
MODEL_DIR = Path(__file__).resolve().parent / "models" / MODEL_NAME
SAMPLE_RATE = 16_000
# 48 kHz I2S frames to 16 kHz Vosk frames.
DECIMATE = audio.RATE // SAMPLE_RATE
LISTEN_GAIN = 8
COOLDOWN_SECONDS = 1.5


def main() -> int:
    if not audio.ready():
        return 1

    try:
        from vosk import KaldiRecognizer, Model, SetLogLevel
    except ImportError:
        print("Install Vosk in a virtualenv:")
        print("  python3 -m venv .venv")
        print("  source .venv/bin/activate")
        print("  pip install vosk")
        return 1

    audio.print_cards()
    capture = audio.find_device("arecord")
    playback = audio.find_device("aplay")
    if capture is None:
        print("No I2S capture device. Enable the overlay, then reboot.")
        audio.print_overlay_help()
        return 1

    model_path = ensure_model()
    if model_path is None:
        return 1

    SetLogLevel(-1)
    recognizer = KaldiRecognizer(Model(str(model_path)), SAMPLE_RATE, GRAMMAR)
    print()
    print("=== Wake word ===")
    print("Listening for Archimedes or Testing. Ctrl+C stops.")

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
    frames_per_read = audio.RATE // 4
    bytes_per_read = frames_per_read * audio.CHANNELS * audio.SAMPLE_WIDTH
    last_hit = 0.0

    try:
        assert recorder.stdout is not None
        while True:
            data = recorder.stdout.read(bytes_per_read)
            if len(data) < bytes_per_read:
                err = ""
                if recorder.stderr is not None:
                    err = recorder.stderr.read().decode("utf-8", "replace").strip()
                print("Wake: microphone stopped.")
                if err:
                    print(err)
                return 1

            pcm = to_vosk_pcm(data)
            heard = None
            if recognizer.AcceptWaveform(pcm):
                heard = wake_word(recognizer.Result())
            else:
                heard = wake_word(recognizer.PartialResult())

            if heard is None:
                continue
            now = time.monotonic()
            if now - last_hit < COOLDOWN_SECONDS:
                continue
            last_hit = now
            on_wake(heard, playback)
            recognizer.Reset()
    except KeyboardInterrupt:
        print()
        print("Wake: stopped.")
        return 0
    finally:
        recorder.terminate()
        try:
            recorder.wait(timeout=2)
        except subprocess.TimeoutExpired:
            recorder.kill()


def on_wake(word: str, playback: str | None) -> None:
    print(f"Wake: {word}")
    if playback is None:
        return
    notes = speaker.ARCHIMEDES_CHIME if word == "archimedes" else speaker.TESTING_CHIME
    speaker.play_phrase(playback, notes, word)


def wake_word(payload: str) -> str | None:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    text = data.get("text") or data.get("partial") or ""
    words = text.lower().split()
    for word in WAKE_WORDS:
        if word in words:
            return word
    return None


def to_vosk_pcm(raw: bytes) -> bytes:
    left = microphone.left_from_raw(raw)
    pcm = bytearray()
    for sample in left[::DECIMATE]:
        boosted = max(-8_388_608, min(8_388_607, sample * LISTEN_GAIN))
        value = max(-32768, min(32767, boosted >> 8))
        pcm.extend(int(value).to_bytes(2, "little", signed=True))
    return bytes(pcm)


def ensure_model() -> Path | None:
    if MODEL_DIR.is_dir():
        return MODEL_DIR

    models = MODEL_DIR.parent
    models.mkdir(parents=True, exist_ok=True)
    archive = models / f"{MODEL_NAME}.zip"
    print(f"Wake: downloading {MODEL_NAME}")
    try:
        urllib.request.urlretrieve(MODEL_URL, archive)
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(models)
    except OSError as err:
        print(f"Wake: could not download the speech model: {err}")
        return None
    finally:
        if archive.exists():
            archive.unlink()

    if not MODEL_DIR.is_dir():
        print("Wake: the speech model did not unpack.")
        return None
    return MODEL_DIR


if __name__ == "__main__":
    raise SystemExit(main())
