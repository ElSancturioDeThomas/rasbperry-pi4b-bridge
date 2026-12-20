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

## Run

Hello world:

```bash
python3 hello.py
```

Speaker and microphone:

```bash
python3 test_audio.py
```

The script runs two tests. First it plays a short 440 Hz tone on the MAX98357A. Then it records four seconds from the INMP441, prints a live level bar while you speak, and plays that recording back. `python3 test_audio.py --speaker-only` or `--mic-only` runs one side.

`alsa-utils` provides `aplay` and `arecord`. If those commands are missing:

```bash
sudo apt-get install -y alsa-utils
```
