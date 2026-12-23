"""The music under a short, written to the story it sits under and played by real recorded instruments.

What it does, and why (the host, 2026-12-23: "It's got to really add. It's got to build. It's got to
really have a point."):

  * THE HOOK: a few soft piano notes: the start of a small tune that stops short of its last note.
  * EVERY TURN IN THE STORY brings something new in, on the exact word it turns: cello, then moving
    piano, violas, a low pulse, violins. A listener feels the story go up a step.
  * THE KEY LINE is nearly bare. Everything lets go just before it, so the words stand alone.
  * RIGHT AFTER IT the full harmony opens up, and the little tune finally gets its last note.
    That is the point the music was making all along.
  * THE END rings out on the home chord.

Three moods: "lift" (hopeful), "tension" (minor, stays open), "tender" (quiet, slower, no pulse).
The notes are chosen here and the instruments are CC0 recordings (instruments/README.md), so the music
belongs to the show and is safe to publish anywhere.
"""
from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

SR = 48000
INSTRUMENTS = Path(__file__).with_name("instruments")

# Chords as (bass note, chord tones as pitch classes). tune: the four-note theme (its last note is the point).
MOODS = {
    "lift": {"bar": 3.0, "pulse": True,
             "open": (38, (2, 9, 4)),                                             # Dsus2: neither happy nor sad yet
             "prog": [(35, (11, 2, 6)), (31, (7, 11, 2)), (38, (2, 6, 9)), (33, (9, 2, 4))],   # Bm G D Asus
             "wait": (31, (7, 11, 2)), "home": (38, (2, 6, 9)),
             "answer": [(38, (2, 6, 9)), (33, (9, 1, 4)), (35, (11, 2, 6)), (31, (7, 11, 2))],
             "tune": (69, 74, 76, 78)},
    "tension": {"bar": 2.8, "pulse": True,
                "open": (38, (2, 9, 4)),
                "prog": [(38, (2, 5, 9)), (34, (10, 2, 5)), (31, (7, 10, 2)), (33, (9, 2, 4))],  # Dm Bb Gm Asus
                "wait": (34, (10, 2, 5)), "home": (38, (2, 5, 9)),
                "answer": [(38, (2, 5, 9)), (34, (10, 2, 5)), (41, (5, 9, 0)), (36, (0, 4, 7))],  # Dm Bb F C
                "tune": (69, 74, 76, 77)},
    "tender": {"bar": 3.6, "pulse": False,
               "open": (43, (7, 2, 9)),
               "prog": [(43, (7, 11, 2)), (40, (4, 7, 11)), (36, (0, 4, 7)), (38, (2, 7, 9))],   # G Em C Dsus
               "wait": (36, (0, 4, 7)), "home": (43, (7, 11, 2)),
               "answer": [(43, (7, 11, 2)), (38, (2, 6, 9)), (40, (4, 7, 11)), (36, (0, 4, 7))],
               "tune": (74, 79, 81, 83)},
}
VOICES = (("cello", 50, 62, 0.25), ("viola", 57, 70, 0.0), ("violin", 66, 82, -0.3))   # low, high, pan
RING = 0.35                # everything lets go this long before the key line
STAGES = 5                 # how many steps the build has
LEVEL = (0.75, 0.80, 0.82, 0.90, 1.0)     # how loud each step is, so the climb is felt
ANSWER = 1.35              # and what comes after the key line, the top of the climb


@lru_cache(maxsize=None)
def _sample(name: str) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(INSTRUMENTS / f"{name}.ogg"), "-f", "f32le", "-ac", "2",
                        "-ar", str(SR), "-"], capture_output=True)
    x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2)
    if r.returncode or not len(x):
        raise RuntimeError(f"can't read the instrument recording {name}: {r.stderr.decode()[-200:]}")
    return x


@lru_cache(maxsize=None)
def _notes(inst: str) -> tuple[int, ...]:
    return tuple(sorted(int(m[1]) for p in INSTRUMENTS.glob(f"{inst}_*.ogg") if (m := re.search(r"_(\d+)$", p.stem))))


class Mix:
    """A stereo track that recorded notes are laid into."""

    def __init__(self, length: float):
        self.dry = np.zeros((int((length + 0.1) * SR), 2), np.float32)
        self.level = 1.0
        self.rng = np.random.default_rng(7)      # the same short always gets the same music

    def lay(self, x: np.ndarray, at: float, gain: float, pan: float = 0.0) -> None:
        i = max(0, int(at * SR))
        n = min(len(x), len(self.dry) - i)
        if n > 0:
            self.dry[i:i + n] += x[:n] * (gain * self.level * np.array([min(1, 1 + pan), min(1, 1 - pan)], np.float32))

    def note(self, inst: str, at: float, dur: float, midi: int, gain: float, attack: float = 0.0,
             release: float = 0.5, pan: float = 0.0) -> None:
        near = min(_notes(inst), key=lambda m: abs(m - midi))
        src = _sample(f"{inst}_{near}")
        step = 2 ** ((midi - near) / 12)
        n = min(int((dur + release) * SR), int((len(src) - 2) / step))
        pos = np.arange(n) * step
        i, f = pos.astype(int), (pos % 1)[:, None].astype(np.float32)
        x = src[i] * (1 - f) + src[i + 1] * f
        env = np.ones(n, np.float32)
        a, r = min(n, int(attack * SR)), min(n, int(release * SR))
        if a:
            env[:a] *= np.sin(np.linspace(0, np.pi / 2, a)) ** 2
        env[n - r:] *= np.cos(np.linspace(0, np.pi / 2, r)) ** 2
        self.lay(x * env[:, None], at, gain, pan)

    def hit(self, name: str, at: float, gain: float) -> None:
        self.lay(_sample(name), at, gain)

    def wet(self, amount: float = 0.32, seconds: float = 2.4) -> np.ndarray:
        """The room: a soft hall, made from decaying noise, dark at the top so it never hisses over words."""
        n = int(seconds * SR)
        t = np.arange(n) / SR
        room = np.random.default_rng(3).normal(size=(n, 2)) * np.exp(-6.9 * t / seconds)[:, None]
        size = 1 << int(np.ceil(np.log2(len(self.dry) + n)))
        f = np.fft.rfftfreq(size, 1 / SR)
        shape = 1 / (1 + (f / 3200) ** 2) * (f / (f + 180))
        ir = np.fft.rfft(np.pad(room, ((int(0.018 * SR), 0), (0, 0))), size, axis=0) * shape[:, None]
        ir /= np.sqrt((np.abs(ir) ** 2).mean())
        out = np.fft.irfft(np.fft.rfft(self.dry, size, axis=0) * ir, size, axis=0)[:len(self.dry)]
        return self.dry + amount * out.astype(np.float32)


def _bars(a: float, b: float, bar: float) -> list[tuple[float, float]]:
    """Whole bars that fill a-b exactly, so a chord always changes on the story's turn."""
    n = max(1, round((b - a) / bar))
    return [(a + (b - a) * i / n, (b - a) / n) for i in range(n)]


def _voicing(tones: tuple[int, ...], before: list[int] | None) -> list[int]:
    """One note each for cello, viola and violin, moving as little as possible from the last chord."""
    out = []
    for k, (_, lo, hi, _) in enumerate(VOICES):
        want = before[k] if before else (lo + hi) // 2
        free = [t for t in tones if t not in {m % 12 for m in out}] or list(tones)
        out.append(min((m for m in range(lo, hi + 1) if m % 12 in free), key=lambda m: (abs(m - want), m)))
    return out


def stages(turns: list[float], key: float) -> list[tuple[float, float, int]]:
    """(start, end, stage 0..STAGES-1) for the way up. Each turn of the story is a step up; a long stretch
    with no turn still climbs, so the music never sits still for more than about ten seconds."""
    marks = [0.0]
    for t in sorted(turns):
        if t - marks[-1] >= 2.0 and key - t >= 2.0:
            marks.append(t)
    while (gap := max(((b - a), a) for a, b in zip(marks, marks[1:] + [key])))[0] > 11.0 and len(marks) < 12:
        marks = sorted(marks + [gap[1] + gap[0] / 2])
    n = len(marks)
    return [(a, b, min(STAGES - 1, i if n >= STAGES else round(i * (STAGES - 1) / max(1, n - 1))))
            for i, (a, b) in enumerate(zip(marks, marks[1:] + [key]))]


def story_music(length: float, turns: list[float], key: tuple[float, float], end_at: float,
                mood: str = "lift") -> np.ndarray:
    """The music for one short, on its clock. turns: seconds where the story turns; key: when the line
    that matters most starts and ends; end_at: the end of the last word."""
    m = MOODS.get(mood) or MOODS["lift"]
    mix = Mix(length)
    key_s, key_e = max(1.5, key[0]), max(key[0] + 0.3, min(key[1], end_at))
    tune = m["tune"]
    quiet = max(0.8, key_s - RING)
    voices: list[int] | None = None
    chord_no = 0

    def strings(at, dur, tones, level, parts, attack=0.35, release=0.7):
        nonlocal voices
        voices = _voicing(tones, voices)
        for (inst, _, _, pan), p in zip(VOICES, voices):
            if inst in parts:
                mix.note(inst, at - 0.08, dur + 0.12, p, level * parts[inst], attack, release, pan)

    def figure(at, dur, bass, tones, level, per_bar):
        """Broken chords on the piano: the thing that moves the talk along."""
        up = sorted(x for x in range(57, 77) if x % 12 in tones)[:4]
        order = [0, 2, 1, 3, 2, 1, 3, 2]
        for i in range(per_bar):
            t = at + dur * i / per_bar + float(mix.rng.normal(0, 0.006))
            mix.note("piano", t, dur / per_bar * 1.9, up[order[i % 8] % len(up)],
                     level * (1.0 if i % 4 == 0 else 0.72) * float(mix.rng.uniform(0.9, 1.08)), release=0.4)
        mix.note("piano", at, dur * 0.95, bass + 12, level * 0.9, release=0.5)

    # the way up: a step at every turn
    for a, b, stage in stages(turns, quiet):
        mix.level = LEVEL[stage]
        if stage and b - a > 2.5:
            mix.hit("drum_soft", a, 0.10 + 0.05 * stage)
        for i, (t, d) in enumerate(_bars(a, b, m["bar"])):
            bass, tones = m["open"] if stage == 0 else m["prog"][chord_no % 4]
            chord_no += stage > 0
            last = t + d > quiet - 0.05
            rel = RING if last else 0.7
            if stage == 0:                         # the hook: the tune starts, and stops short of its last note
                for j, p in enumerate(tune[:3] if i % 2 == 0 else tune[:2]):
                    mix.note("piano", t + d * (0.0, 0.25, 0.5)[j], d * 0.8, p, (0.62, 0.5, 0.55)[j], release=0.6)
                mix.note("piano", t, d, bass + 12, 0.45, release=0.7)
                mix.note("cello", t, d, bass + 12, 0.16 + 0.05 * (i > 0), 1.2, rel)
                continue
            parts = {"cello": 0.8} if stage == 1 else {"cello": 0.8, "viola": 0.75} if stage < 4 else \
                {"cello": 0.85, "viola": 0.8, "violin": 0.75}
            if stage == 3:
                parts["violin"] = 0.45
            swell = 1 + 0.12 * i
            strings(t, d, tones, (0.0, 0.30, 0.38, 0.46, 0.58)[stage] * swell, parts, release=rel)
            figure(t, d, bass, tones, (0.0, 0.42, 0.50, 0.58, 0.66)[stage], 4 if stage == 1 else 8)
            if stage >= 2:
                mix.note("bass", t, d, bass, (0, 0, 0.35, 0.45, 0.55)[stage], 0.15, rel)
            if m["pulse"] and stage >= 3:          # a heartbeat, two soft beats a bar
                for beat in (0.0, 0.5):
                    mix.hit("drum_soft", t + d * beat, (0.16, 0.26)[stage - 3])
    mix.level = 1.0
    if quiet > 6:                                  # the breath in before the line
        swell = _sample("cymbal_swell")
        top = int(np.argmax(np.convolve(np.abs(swell).max(1), np.ones(4800) / 4800, "same")))
        cut = swell[max(0, top - int(2.2 * SR)):top].copy()
        cut *= (np.linspace(0, 1, len(cut)) ** 2)[:, None]
        cut[-2400:] *= np.linspace(1, 0, min(2400, len(cut)))[:, None]
        mix.lay(cut, quiet - len(cut) / SR + 0.1, 0.16)

    # the key line, nearly bare: one low held note, one piano note under its first word
    bass, tones = m["wait"]
    mix.note("cello", key_s - 0.1, max(0.4, key_e - key_s - 0.2), bass + 12, 0.20, 0.5, 0.4)
    mix.note("piano", key_s, max(1.0, key_e - key_s), tune[0], 0.30, release=0.6)

    # right after it: the answer
    mix.level = ANSWER
    full = {"cello": 0.9, "viola": 0.85, "violin": 0.9}
    land = end_at + 0.08

    def arrive(at, dur, level, chord, tune_too=True):
        bass, tones = chord
        mix.hit("drum_deep", at, 0.55 * level)
        mix.note("bass", at, dur, bass, 0.6 * level, 0.06, 0.9)
        mix.note("piano", at, dur, bass + 12, 0.75 * level, release=1.0)
        strings(at, dur, tones, 0.62 * level, full, attack=0.22, release=1.0)
        if tune_too:                              # the tune, whole at last: it lands on the note it was missing
            step = min(0.36, dur / 5)
            for j, p in enumerate(tune):
                mix.note("piano", at + 0.02 + j * step, dur if j == 3 else step * 2.2, p,
                         (0.6, 0.62, 0.68, 0.9)[j] * level, release=0.8)

    if land - key_e > 2.2:                        # he goes on after the key line: carry him home
        first = True
        for i, (t, d) in enumerate(_bars(key_e + 0.05, land, m["bar"])):
            bass, tones = m["answer"][i % 4]
            if first:
                arrive(t, d, 0.85, (bass, tones))
            else:
                strings(t, d, tones, 0.48, full)
                figure(t, d, bass, tones, 0.55, 8)
                mix.note("bass", t, d, bass, 0.45, 0.15, 0.6)
                if m["pulse"]:
                    mix.hit("drum_soft", t, 0.24)
            first = False
        arrive(land, length - land + 0.3, 1.0, m["home"], tune_too=False)
        mix.note("piano", land, length - land, tune[3], 0.85, release=0.8)
        mix.note("piano", land + 0.35, length - land, tune[3] + (12 if tune[3] < 80 else 0), 0.5, release=0.8)
    else:
        arrive(land, length - land + 0.3, 1.0, m["home"])

    x = mix.wet()
    return 0.6 * np.tanh(x[:int(length * SR)] * (1.0 / max(1e-6, float(np.percentile(np.abs(x), 99.9)))))
