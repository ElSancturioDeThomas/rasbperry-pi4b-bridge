#!/usr/bin/env python3
"""Listen on the INMP441 for the wake words Archimedes and Testing.

The recognizer runs offline with Vosk. The first run downloads the small
English model into models/. A wake word must be the whole finished phrase,
with high confidence. Nearby words such as arch or aristotle are ignored.
Testing plays a chime and returns to listening. Archimedes plays a chime,
records the next phrase, plays a second chime, then plays the phrase back.
Ctrl+C stops.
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
MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
MODEL_DIR = Path(__file__).resolve().parent / "models" / MODEL_NAME
SAMPLE_RATE = 16_000
# 48 kHz I2S frames to 16 kHz Vosk frames.
DECIMATE = audio.RATE // SAMPLE_RATE
LISTEN_GAIN = 8
MIN_CONFIDENCE = 0.90
COOLDOWN_SECONDS = 1.5
# 24-bit peak that counts as speech after the wake word.
SPEECH_PEAK = 40_000
WAIT_FOR_SPEECH_SECONDS = 4
MAX_UTTERANCE_SECONDS = 8
SILENCE_CHUNKS = 4  # 1 second of quiet ends the phrase
CHUNK_SECONDS = 0.25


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
    recognizer = KaldiRecognizer(Model(str(model_path)), SAMPLE_RATE)
    recognizer.SetWords(True)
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
    last_hit = 0.0

    try:
        assert recorder.stdout is not None
        while True:
            data = read_chunk(recorder)
            if data is None:
                return 1

            pcm = to_vosk_pcm(data)
            if not recognizer.AcceptWaveform(pcm):
                continue

            payload = recognizer.Result()
            heard = wake_word(payload)
            if heard is None:
                ignored = transcript(payload)
                if ignored:
                    print(f"Wake: ignored {ignored!r}")
                continue

            now = time.monotonic()
            if now - last_hit < COOLDOWN_SECONDS:
                continue
            last_hit = now
            on_wake(heard, playback, recorder)
            recognizer.Reset()
            drain(recorder, chunks=2)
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


def on_wake(word: str, playback: str | None, recorder: subprocess.Popen[bytes]) -> None:
    print(f"Wake: {word}")
    if word == "testing":
        if playback is not None:
            speaker.play_phrase(playback, speaker.TESTING_CHIME, word)
            drain(recorder, chunks=2)
        print("Wake: listening again.")
        return

    if playback is not None:
        print("Wake: recording starts.")
        speaker.play_phrase(playback, speaker.RECORD_START_CHIME, "record start")
        drain(recorder, chunks=2)

    print("Wake: speak now.")
    left = record_utterance(recorder)
    if playback is not None:
        speaker.play_phrase(playback, speaker.RECORD_END_CHIME, "record end")
        drain(recorder, chunks=2)

    if not left:
        print("Wake: no phrase heard.")
        return
    if playback is None:
        print("Wake: captured a phrase, but no speaker is available.")
        return

    path = Path("/tmp/wake-phrase.wav")
    microphone.write_playback(path, left)
    print("Wake: playing the phrase.")
    played = audio.run(["aplay", "-D", playback, "-q", str(path)])
    if played.returncode != 0:
        print("Wake: playback failed.")
        print(played.stderr.strip() or played.stdout.strip())
        return
    print("Wake: playback finished. Listening again.")


def record_utterance(recorder: subprocess.Popen[bytes]) -> list[int]:
    left: list[int] = []
    heard_speech = False
    silent = 0
    waited = 0.0
    spoken = 0.0

    while True:
        data = read_chunk(recorder)
        if data is None:
            return left
        chunk = microphone.left_from_raw(data)
        peak = max((abs(sample) for sample in chunk), default=0)

        if not heard_speech:
            waited += CHUNK_SECONDS
            if peak >= SPEECH_PEAK:
                heard_speech = True
                left.extend(chunk)
                spoken += CHUNK_SECONDS
            elif waited >= WAIT_FOR_SPEECH_SECONDS:
                return []
            continue

        left.extend(chunk)
        spoken += CHUNK_SECONDS
        if peak < SPEECH_PEAK:
            silent += 1
        else:
            silent = 0
        if silent >= SILENCE_CHUNKS or spoken >= MAX_UTTERANCE_SECONDS:
            return left


def wake_word(payload: str) -> str | None:
    data = parse_result(payload)
    if data is None:
        return None
    text = (data.get("text") or "").strip().lower()
    if text not in WAKE_WORDS:
        return None
    words = data.get("result") or []
    if len(words) != 1 or words[0].get("word", "").lower() != text:
        return None
    if float(words[0].get("conf", 0)) < MIN_CONFIDENCE:
        return None
    return text


def transcript(payload: str) -> str:
    data = parse_result(payload)
    if data is None:
        return ""
    return (data.get("text") or "").strip().lower()


def parse_result(payload: str) -> dict | None:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def to_vosk_pcm(raw: bytes) -> bytes:
    left = microphone.left_from_raw(raw)
    pcm = bytearray()
    for sample in left[::DECIMATE]:
        boosted = max(-8_388_608, min(8_388_607, sample * LISTEN_GAIN))
        value = max(-32768, min(32767, boosted >> 8))
        pcm.extend(int(value).to_bytes(2, "little", signed=True))
    return bytes(pcm)


def read_chunk(recorder: subprocess.Popen[bytes]) -> bytes | None:
    frames_per_read = int(audio.RATE * CHUNK_SECONDS)
    bytes_per_read = frames_per_read * audio.CHANNELS * audio.SAMPLE_WIDTH
    assert recorder.stdout is not None
    data = recorder.stdout.read(bytes_per_read)
    if len(data) < bytes_per_read:
        err = ""
        if recorder.stderr is not None:
            err = recorder.stderr.read().decode("utf-8", "replace").strip()
        print("Wake: microphone stopped.")
        if err:
            print(err)
        return None
    return data


def drain(recorder: subprocess.Popen[bytes], chunks: int) -> None:
    for _ in range(chunks):
        if read_chunk(recorder) is None:
            return


def download_model(archive: Path) -> None:
    with urllib.request.urlopen(MODEL_URL, timeout=30) as response:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last_print = 0
        with archive.open("wb") as out:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if done - last_print >= 512 * 1024 or (total and done == total):
                    if total:
                        print(f"Wake: downloaded {done // 1024} / {total // 1024} KB")
                    else:
                        print(f"Wake: downloaded {done // 1024} KB")
                    last_print = done


def ensure_model() -> Path | None:
    if MODEL_DIR.is_dir():
        return MODEL_DIR

    models = MODEL_DIR.parent
    models.mkdir(parents=True, exist_ok=True)
    archive = models / f"{MODEL_NAME}.zip"
    print(f"Wake: downloading {MODEL_NAME}")
    print(f"Wake: {MODEL_URL}")
    try:
        download_model(archive)
        print("Wake: unpacking the speech model")
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(models)
    except OSError as err:
        print(f"Wake: could not download the speech model: {err}")
        print("Wake: check the Pi internet connection, then run python3 wake.py again.")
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
