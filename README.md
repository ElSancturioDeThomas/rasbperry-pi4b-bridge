# Raspberry Pi 4B Bridge

A first program the Pi can pull and run. The MAX98357A amplifier and the INMP441 microphone share the Pi I2S clocks.

## Wiring

Power the Pi off before moving wires. The microphone is 3.3 V only.

| MAX98357A | Raspberry Pi 4 B | Header pin |
| --- | --- | --- |
| Vin | 5 V | 2 |
| GND | GND | 14 |
| BCLK | GPIO18, shared with microphone SCK | 12 |
| LRC | GPIO19, shared with microphone WS | 35 |
| DIN | GPIO21 | 40 |
| GAIN | Leave unconnected for the default 9 dB gain | — |
| SD | Leave unconnected if the board plays sound that way | — |
| Speaker + and − | The two speaker leads, neither connected to GND | — |

The microphone pin names below are the ones printed on the INMP441 board, looking at the face with the labels.

| Diagram position | Microphone pin | Raspberry Pi 4 B | Header pin |
| --- | --- | --- | --- |
| Top left | L/R | GND | 9 |
| Top middle | WS | GPIO19 | 35 |
| Top right | SCK | GPIO18 | 12 |
| Bottom left | GND | GND | 6 |
| Bottom middle | VDD | 3.3 V, never 5 V | 1 |
| Bottom right | SD | GPIO20 | 38 |

L/R on GND selects the left channel. SD on GPIO20 is the data wire into the Pi.

## Enable I2S

On the Pi, add these lines to `/boot/firmware/config.txt`, then reboot:

```text
dtparam=i2s=on
dtoverlay=googlevoicehat-soundcard
```

That overlay is already in Raspberry Pi OS. It exposes one I2S card for both the microphone and the amplifier.

## Files

| File | What it does |
| --- | --- |
| `hello.py` | Prints a greeting. |
| `audio.py` | Finds the I2S card and writes WAV files. |
| `speaker.py` | Plays the four-note startup tune on the MAX98357A. |
| `microphone.py` | Records the INMP441, prints a live level bar, and plays the clip back. |
| `wake.py` | Listens for the wake words Archimedes and Testing. |
| `main.py` | Runs the speaker test, then the microphone test. |

## Run

Hello world:

```bash
python3 hello.py
```

Both audio tests:

```bash
python3 main.py
```

One side at a time:

```bash
python3 speaker.py
python3 microphone.py
```

`python3 main.py --speaker-only` or `--mic-only` does the same split from `main.py`.

Wake words:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 wake.py
```

The first run downloads the small English Vosk model, about 40 MB, and prints progress. Say **Archimedes** or **Testing** as the whole word. Nearby words such as arch or aristotle are ignored. **Testing** plays a chime and returns to listening. **Archimedes** plays a chime, records the next phrase, plays a second chime, then plays that phrase back. Ctrl+C stops.

If that download stalls, fetch the model by hand and run `wake.py` again:

```bash
mkdir -p models
cd models
wget https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
unzip vosk-model-small-en-us-0.15.zip
cd ..
python3 wake.py
```

`alsa-utils` provides `aplay` and `arecord`. If those commands are missing:

```bash
sudo apt-get install -y alsa-utils
```
