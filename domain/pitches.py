"""Read reference pitches written as note names or tuner frequencies.

The score library is tuned to twelve-tone equal temperament with A4 at 440 Hz.
A frequency copied from a tuner (``440Hz`` or ``0.440kHz``) therefore names the
same sounding pitch as the written note ``A4``.
"""
from dataclasses import dataclass
from math import floor, isfinite, log2
import re
import unicodedata

LIBRARY_A4_HZ = 440.0

NOTE_NAMES = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
SPELLINGS = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
NOTE_TEXT = re.compile(r"([a-g])([#b]?)(-?\d{1,2})")
FREQUENCY_TEXT = re.compile(r"([0-9]+(?:\.[0-9]+)?)(hz|khz|hertz|kil(o)?hertz|赫兹|千赫(兹)?)?")


@dataclass(frozen=True)
class Pitch:
    note: str
    midi: int
    source: str
    frequency_hz: float | None


def _normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = value.replace("♯", "#").replace("♭", "b")
    return " ".join(value.split())


def _spell(midi):
    return f"{SPELLINGS[midi % 12]}{midi // 12 - 1}"


def _midi_from_frequency(frequency):
    if not isfinite(frequency) or frequency <= 0:
        return None
    step = 69 + 12 * log2(frequency / LIBRARY_A4_HZ)
    midi = floor(step + 0.5)
    if not 0 <= midi <= 127:
        return None
    return midi


def parse_reference(value):
    """Return a :class:`Pitch` or ``None`` when the text is not a pitch."""
    text = _normalize(value)
    compact = text.replace(" ", "")
    match = NOTE_TEXT.fullmatch(compact)
    if match:
        pitch, accidental, octave = match.groups()
        delta = {"#": 1, "b": -1, "": 0}[accidental]
        midi = (int(octave) + 1) * 12 + NOTE_NAMES[pitch] + delta
        if not 0 <= midi <= 127:
            return None
        return Pitch(_spell(midi), midi, "note", None)
    match = FREQUENCY_TEXT.fullmatch(compact)
    if match:
        number, unit = match.groups()[:2]
        frequency = float(number)
        if unit in ("khz", "khertz", "kilohertz", "千赫", "千赫兹"):
            frequency *= 1000.0
        midi = _midi_from_frequency(frequency)
        if midi is None:
            return None
        return Pitch(_spell(midi), midi, "frequency", frequency)
    return None


def shift(pitch, steps):
    """Return the sounding pitch after a dictionary transposition."""
    if pitch is None:
        return None
    midi = pitch.midi + steps
    if not 0 <= midi <= 127:
        return None
    return Pitch(_spell(midi), midi, pitch.source, pitch.frequency_hz)


def round_tenths(value):
    """Round a positive frequency to one decimal place, half away from zero."""
    return floor(value * 10 + 0.5) / 10


def frequency_hz(midi, a4_hz):
    """Concert frequency of ``midi`` under an equal-tempered ``a4_hz``."""
    return round_tenths(a4_hz * 2 ** ((midi - 69) / 12))
