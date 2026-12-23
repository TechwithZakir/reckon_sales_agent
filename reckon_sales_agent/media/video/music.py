"""Background music composed by the app itself (pure, stdlib only; no outside service, no third-party audio).

Each style is a short four-bar loop of soft chords, bass and, for the livelier styles, a light rhythm, built from
sine waves and seeded noise, so the same request always gives the same sound. Notes that ring past the end wrap to
the start, which makes the loop join without a click. ``compose`` repeats it to the video's length and fades it in
and out. The result is a 16-bit mono WAV for FFmpeg.
"""

from __future__ import annotations

import math
import random
import struct
import sys
from array import array
from functools import lru_cache

from reckon_sales_agent.contracts.errors import ValidationFailed

RATE = 44100
PEAK = 0.5                      # about -6 dB below full scale, so nothing can clip before the mix
FADE_IN, FADE_OUT = 1.0, 1.5
STYLES = ("calm", "upbeat", "corporate")
CHOICES = ("none", *STYLES)
LABELS = {"calm": "Calm", "upbeat": "Upbeat", "corporate": "Corporate"}

# tempo, four chords (MIDI notes, one per bar), bass beats within a bar, kick beats, hat beats, arpeggio
_SETUP = {
    "calm": (72, ((60, 64, 67), (57, 60, 64), (53, 57, 60), (55, 59, 62)), (0,), (), (), False),
    "upbeat": (116, ((60, 64, 67), (55, 59, 62), (57, 60, 64), (53, 57, 60)), (0, 1.5, 2, 3), (0, 2),
               (0.5, 1.5, 2.5, 3.5), True),
    "corporate": (96, ((60, 64, 67), (53, 57, 60), (57, 60, 64), (55, 59, 62)), (0, 2), (0,), (1, 3), True),
}


def _hz(midi: int) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _tone(buf: list[float], start: int, length: int, freq: float, amp: float, attack: float, release: float,
          overtone: float = 0.0) -> None:
    size, step = len(buf), 2 * math.pi * freq / RATE
    rise, fall = max(1, int(attack * RATE)), max(1, int(release * RATE))
    sin = math.sin
    for i in range(length):
        level = min(1.0, i / rise, (length - i) / fall)
        buf[(start + i) % size] += amp * level * (sin(step * i) + overtone * sin(2 * step * i))


def _kick(buf: list[float], start: int) -> None:
    phase, size = 0.0, len(buf)
    for i in range(int(0.18 * RATE)):
        t = i / RATE
        phase += 2 * math.pi * (45 + 70 * math.exp(-t * 30)) / RATE
        buf[(start + i) % size] += 0.35 * math.exp(-t * 22) * min(1.0, i / 40) * math.sin(phase)


def _hat(buf: list[float], start: int, noise: random.Random) -> None:
    size, before = len(buf), 0.0
    for i in range(int(0.05 * RATE)):
        value = noise.uniform(-1, 1)
        buf[(start + i) % size] += 0.05 * math.exp(-i / RATE * 90) * (value - before)    # high-passed
        before = value


@lru_cache(maxsize=len(STYLES))
def _loop(style: str) -> tuple[float, ...]:
    tempo, chords, bass, kicks, hats, arpeggio = _SETUP[style]
    beat = int(RATE * 60 / tempo)
    bar = beat * 4
    buf = [0.0] * (bar * len(chords))
    noise = random.Random(style)
    for number, chord in enumerate(chords):
        origin = number * bar
        for note in chord:
            _tone(buf, origin, int(bar * 1.15), _hz(note), 0.11, 0.35, 0.6, 0.18)
        for at in bass:
            _tone(buf, origin + int(at * beat), int(beat * (3.6 if len(bass) == 1 else 0.8)), _hz(chord[0] - 24),
                  0.22, 0.02, 0.15, 0.25)
        if arpeggio:
            for eighth in range(8):
                _tone(buf, origin + eighth * beat // 2, beat // 2, _hz(chord[eighth % 3] + 12), 0.05, 0.005, 0.18)
        for at in kicks:
            _kick(buf, origin + int(at * beat))
        for at in hats:
            _hat(buf, origin + int(at * beat), noise)
    scale = PEAK / max(abs(v) for v in buf)
    return tuple(v * scale for v in buf)


def compose(style: str, seconds: float) -> bytes:
    """A WAV of ``seconds`` seconds in the chosen style."""
    if style not in STYLES:
        raise ValidationFailed("Choose the background music from the list.", f"music style {style!r}")
    if not 0.1 <= float(seconds) <= 600:
        raise ValidationFailed("A video setting is out of range.", f"music seconds={seconds!r}")
    loop, total = _loop(style), round(float(seconds) * RATE)
    rise = min(int(FADE_IN * RATE), total // 2)
    fall = min(int(FADE_OUT * RATE), total // 2)
    samples = array("h", bytes(2 * total))
    for i in range(total):
        level = 1.0
        if i < rise:
            level = i / rise
        if total - 1 - i < fall:
            level = min(level, (total - 1 - i) / fall)
        samples[i] = int(loop[i % len(loop)] * level * 32767)
    if sys.byteorder == "big":
        samples.byteswap()
    data = samples.tobytes()                   # a plain 16-bit mono WAV, built in memory
    header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, 1, RATE, RATE * 2,
                         2, 16, b"data", len(data))
    return header + data
