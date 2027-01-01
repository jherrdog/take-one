"""A cinematic cold open in the style of the big interview shows, with an original score.

The shape (studied from Diary of a CEO's trailers and YouTube retention research):
  1. HOOK: open mid-thought on the most surprising line (the flip), extreme close-up,
     big keyword text, no intro, no logo
  2. WHO and WHY CARE: the person at the centre, shown at their best; warm, bright music
     and a laugh if there is one (the high before the low)
  3. THE TURN: the music cuts out dead on the bad news; picture drains to black and white
  4. THE LOW: the hardest lines sit in silence or near it; never explain, never resolve
  5. THE RISE: colour and music come back under a run of quick, defiant lines
  6. CLIFFHANGER: the last line opens the episode's question (often the title itself)
     over the peak, then the hit and straight onto the episode title (no second card)
Never give away the answer: the cold open asks, the episode answers.

    python -m clipengine.coldopen <video> --clips <Clips folder> --plan coldopen.json

coldopen.json lists the bites in order:
  {"title_lines": ["optional", "ends on the episode title"],
   "bites": [{"s": 5, "e": 5, "from": "optional first words", "to": "optional last words",
              "frame": "wide|medium|tight|xtight", "push": true, "boom": true, "black": 0.4,
              "grade": "mono|warm", "kw": {"word": "BIG TEXT"}, "hardcut": true,
              "section": "A|L|B|S|C|D"}, ...]}
Sections drive the score: A = opening/story (soft piano and strings), L = light (bright, warm,
major), B = emotional (sparse), S = silence (music out; "hardcut" kills it dead on the first
word), C = the rise (pulse and build), D = the peak (big resolving chord).
"kw" swaps the rolling captions for big keyword text: each spoken trigger word puts up its text.

Music is composed here, note by note, and played with the FluidR3 General MIDI soundfont
(MIT licence), so it is original and safe to publish anywhere.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import captions
from .brand import DISPLAY_FONT, BODY_FONT, ass_color, BLACK, CREAM, RED, FONTS_DIR, ffmpeg_color
from .media import movavg, probe, run
from .reframe import track
from .render import _ass_path, _encode_args, concat, finished_encode_args
from .episode import ZOOM, show_grade, real_edges, card_ass, face_center, crop_for, load_audio, polished, voice_track, write_wav, SR
from .voice import soften_s

FPS = 30
W, H = 1920, 1080
BAR = 104                 # cinematic letterbox, 2.2:1 picture
def _find_soundfont() -> str | None:
    """FluidR3 GM: apt's path in the cloud; on the Mac, where make-clips.sh puts it (or Homebrew's share)."""
    import glob
    import os
    cands = [os.environ.get("CLIPENGINE_SOUNDFONT") or "", "/usr/share/sounds/sf2/FluidR3_GM.sf2",
             str(Path.home() / "Library/Application Support/Take One/FluidR3_GM.sf2"),
             str(Path.home() / ".config/take-one-studio/FluidR3_GM.sf2"),
             *sorted(glob.glob("/opt/homebrew/share/soundfonts/*.sf[23]")),
             *sorted(glob.glob("/usr/local/share/soundfonts/*.sf[23]"))]
    return next((c for c in cands if c and Path(c).exists()), None)


SOUNDFONT = _find_soundfont() or "/usr/share/sounds/sf2/FluidR3_GM.sf2"


# ---------- picking the exact words ----------

LEAD_WARMUP = {"so", "um", "uh", "and", "but", "like", "well", "okay", "ok", "yeah", "anyway", "alright"}


def _trim_lead(ws: list[dict]) -> list[dict]:
    """A cold open line starts on its first real word: no "And", "So", "Like," and no false start
    ("I, someone just paid me": a lone word cut off by a comma and a pause). Never trims a line away."""
    i = 0
    while i < len(ws) - 2:
        w, nxt = ws[i], ws[i + 1]
        bare = re.sub(r"[^a-z']", "", w["w"].lower())
        false_start = (w["w"].endswith((",", "-", "—")) and len(bare) <= 4
                       and (nxt["s"] - w["e"] > 0.35 or w["e"] - w["s"] < 0.05))
        if bare in LEAD_WARMUP or false_start:
            i += 1
            continue
        break
    return ws[i:]


def resolve_bites(spec: list[dict], tr: dict) -> list[dict]:
    words, by_id = tr["words"], {s["id"]: s for s in tr["sentences"]}
    out = []
    for b in spec:
        s0, s1 = by_id[b["s"]], by_id[b.get("e", b["s"])]
        ws = words[s0["w0"]:s1["w1"] + 1]
        if b.get("from"):
            target = [re.sub(r"[^a-z']", "", x) for x in b["from"].lower().split()]
            for i in range(len(ws)):
                got = [re.sub(r"[^a-z']", "", x["w"].lower()) for x in ws[i:i + len(target)]]
                if got == target:
                    ws = ws[i:]
                    break
        else:
            ws = _trim_lead(ws)
        if b.get("to"):
            target = [re.sub(r"[^a-z']", "", x) for x in b["to"].lower().split()]
            for i in range(len(ws) - len(target), -1, -1):
                got = [re.sub(r"[^a-z']", "", x["w"].lower()) for x in ws[i:i + len(target)]]
                if got == target:
                    ws = ws[:i + len(target)]
                    break
        # a pause inside a line kills the pace: cut it out, and change framing so it reads as a cut
        pieces, cur = [], [ws[0]]
        for w in ws[1:]:
            if w["s"] - cur[-1]["e"] > MAX_PAUSE:
                pieces.append(cur)
                cur = []
            cur.append(w)
        pieces.append(cur)
        for k, pw in enumerate(pieces):
            nb = dict(b)
            if k > 0:
                nb.update(boom=False, push=False, hardcut=False, lead=0.08,
                          frame=NEXT_FRAME.get(out[-1].get("frame", "wide"), "medium"))
            start = max(0.0, pw[0]["s"] - nb.get("lead", 0.12))       # a line can open the recording
            end = pw[-1]["e"] + (b.get("tail", 0.18) if k == len(pieces) - 1 else 0.12)
            after = [w["s"] for w in words if w["s"] >= pw[-1]["e"] - 0.02 and w is not pw[-1]]
            if after:                                 # however long a tail is asked for, the next word never starts in it
                end = min(end, max(pw[-1]["e"], min(after) - NEXT_WORD_GAP))
            out.append({**nb, "start": round(start, 3), "end": round(end, 3),
                        "text": " ".join(w["w"] for w in pw), "words": pw})
    return out


MAX_PAUSE = 0.6
NEXT_WORD_GAP = 0.03    # seconds left before whatever he said next
NEXT_FRAME = {"wide": "medium", "medium": "tight", "tight": "medium", "xtight": "tight"}


# ---------- sound design ----------

def boom(sr: int = SR) -> np.ndarray:
    t = np.arange(int(1.6 * sr)) / sr
    f = 58 * np.exp(-t * 1.6) + 30
    ph = 2 * np.pi * np.cumsum(f) / sr
    body = np.sin(ph) * np.exp(-t * 2.4)
    rng = np.random.default_rng(7)
    click = rng.standard_normal(len(t)) * np.exp(-t * 60) * 0.35
    k = np.ones(25) / 25
    click = np.convolve(click, k, mode="same")
    x = body + click
    return (x / np.abs(x).max()).astype(np.float32)


def riser(length: float, sr: int = SR) -> np.ndarray:
    t = np.arange(int(length * sr)) / sr
    rng = np.random.default_rng(3)
    n = rng.standard_normal(len(t))
    out = np.zeros_like(t)
    # filtered noise opening up: crude moving-average lowpass that narrows over time
    for a, b, k in ((0.0, 0.5, 60), (0.5, 0.8, 25), (0.8, 1.01, 8)):
        seg = (t >= a * length) & (t < b * length)
        out[seg] = movavg(n, k)[seg]
    env = (t / length) ** 2.2
    return (out * env / max(1e-6, np.abs(out).max())).astype(np.float32)


# ---------- the score ----------

class Score:
    """Notes placed in seconds (tempo fixed at 60 bpm, so a beat is a second)."""
    TPB = 960

    def __init__(self):
        self.ev = []   # (tick, kind, channel, a, b)

    def tick(self, t):
        return int(round(t * self.TPB))

    def note(self, t, dur, pitch, vel, ch):
        if dur <= 0.02:
            return
        self.ev.append((self.tick(t), 1, ch, pitch, int(np.clip(vel, 1, 127))))
        self.ev.append((self.tick(t + dur), 0, ch, pitch, 0))

    def cc(self, t, ch, num, val):
        self.ev.append((self.tick(t), 2, ch, num, int(np.clip(val, 0, 127))))

    def ramp(self, t0, t1, ch, v0, v1, num=11, steps=None):
        steps = steps or max(2, int((t1 - t0) * 8))
        for i in range(steps + 1):
            self.cc(t0 + (t1 - t0) * i / steps, ch, num, v0 + (v1 - v0) * i / steps)

    def write(self, path: Path, programs: dict[int, int]):
        import mido
        mid = mido.MidiFile(ticks_per_beat=self.TPB)
        tr = mido.MidiTrack()
        mid.tracks.append(tr)
        tr.append(mido.MetaMessage("set_tempo", tempo=1_000_000, time=0))
        for ch, prog in programs.items():
            tr.append(mido.Message("program_change", channel=ch, program=prog, time=0))
            tr.append(mido.Message("control_change", channel=ch, control=91, value=70, time=0))  # reverb
            tr.append(mido.Message("control_change", channel=ch, control=7, value=110, time=0))
        last = 0
        for tk, kind, ch, a, b in sorted(self.ev, key=lambda e: (e[0], e[1])):
            dt = tk - last
            last = tk
            if kind == 2:
                tr.append(mido.Message("control_change", channel=ch, control=a, value=b, time=dt))
            elif kind == 1:
                tr.append(mido.Message("note_on", channel=ch, note=a, velocity=b, time=dt))
            else:
                tr.append(mido.Message("note_off", channel=ch, note=a, velocity=0, time=dt))
        mid.save(str(path))


PIANO, STRINGS, CELLO, TIMP, CHOIR, BASS = 0, 1, 2, 3, 4, 5
PROGRAMS = {PIANO: 0, STRINGS: 49, CELLO: 42, TIMP: 47, CHOIR: 52, BASS: 43}

# D minor: i - VI - III - VII, then the lift to D major
CHORDS = {
    "Dm": [50, 57, 62, 65, 69], "Bb": [46, 53, 58, 62, 65], "F": [41, 53, 57, 60, 65],
    "C": [48, 55, 60, 64, 67], "Gm": [43, 55, 58, 62, 67], "D": [50, 57, 62, 66, 69], "A": [45, 57, 61, 64, 69],
}
PROG = ["Dm", "Bb", "F", "C"]


def compose(sections: list[tuple[str, float, float]], total: float, final_hit: float) -> Score:
    """sections: (name, start, end) in seconds on the cold-open timeline."""
    sc = Score()
    for name, a, b in sections:
        if name == "A":       # story: soft strings bed + a quiet piano figure, chord every ~3.2 s
            span, t, k = 3.2, a, 0
            sc.ramp(a, min(b, a + 3), STRINGS, 40, 78)
            while t < b - 0.3:
                ch = CHORDS[PROG[k % 4]]
                d = min(span, b - t)
                for p in ch[:3]:
                    sc.note(t, d + 0.15, p, 52, STRINGS)
                sc.note(t, d + 0.15, ch[0] - 12, 50, CELLO)
                # piano: falling three-note figure, one octave up
                fig = [ch[4] + 12, ch[3] + 12, ch[2] + 12, ch[3] + 12]
                for i, p in enumerate(fig):
                    if t + i * 0.8 < b - 0.2:
                        sc.note(t + i * 0.8, 1.4, p, 58 - i * 4, PIANO)
                t += span
                k += 1
        elif name == "L":     # light: the high before the low; bright major, bouncing piano
            beat = 60 / 100
            sc.ramp(a, min(b, a + 2), STRINGS, 50, 80)
            prog = ["F", "C", "Bb", "C"]
            t, k = a, 0
            while t < b - 0.05:
                ch = CHORDS[prog[(k // 4) % 4]]
                if k % 4 == 0:
                    d = min(beat * 4, b - t)
                    for p in ch[1:4]:
                        sc.note(t, d + 0.05, p, 50, STRINGS)
                    sc.note(t, d + 0.05, ch[0] - 12, 52, CELLO)
                # piano: root-fifth-tenth broken chord in eighths, up high and light
                fig = [ch[0] + 12, ch[1] + 12, ch[2] + 12, ch[3] + 12]
                for j in range(2):
                    if t + j * beat / 2 < b - 0.05:
                        sc.note(t + j * beat / 2, beat * 0.45, fig[(2 * k + j) % 4] + 12, 62 if j == 0 else 50, PIANO)
                t += beat
                k += 1
        elif name == "B":     # emotional: held minor chord, single piano notes far apart
            sc.ramp(a, b, STRINGS, 72, 52)
            chs = ["Dm", "Bb", "Gm", "A"]
            span = max(2.5, (b - a) / 4)
            for i in range(4):
                t = a + i * span
                if t >= b - 0.3:
                    break
                ch = CHORDS[chs[i]]
                d = min(span, b - t)
                for p in ch[:3]:
                    sc.note(t, d + 0.1, p, 46, STRINGS)
                sc.note(t, d + 0.1, ch[0] - 12, 44, CELLO)
                sc.note(t + 0.05, 2.5, ch[2] + 24, 50, PIANO)
        elif name == "C":     # the rise: pulse on every beat, strings swell, piano arpeggios
            beat = 60 / 96
            sc.ramp(a, b, STRINGS, 60, 120)
            sc.ramp(a, b, CELLO, 70, 120)
            sc.ramp(a, b, PIANO, 80, 120)
            t, k = a, 0
            while t < b - 0.05:
                ch = CHORDS[PROG[(k // 4) % 4]]
                prog_t = (t - a) / max(0.1, b - a)
                sc.note(t, beat * 0.9, ch[0] - 12, int(60 + 50 * prog_t), CELLO)
                if k % 2 == 0:
                    sc.note(t, beat * 0.5, 38 if k % 4 == 0 else 45, int(50 + 60 * prog_t), TIMP)
                if k % 4 == 0:
                    for p in ch[1:4]:
                        sc.note(t, beat * 4, p + 12, int(60 + 40 * prog_t), STRINGS)
                for j, p in enumerate([ch[2] + 12, ch[3] + 12]):
                    sc.note(t + j * beat / 2, beat * 0.6, p, int(50 + 40 * prog_t), PIANO)
                t += beat
                k += 1
        elif name == "D":     # the peak: Bb - C - D major, choir and strings, timpani roll
            sc.cc(a, STRINGS, 11, 127)
            sc.cc(a, CHOIR, 11, 110)
            mid = a + (b - a) * 0.45
            for (t0, t1, c) in ((a, mid, "Bb"), (mid, b, "C")):
                for p in CHORDS[c][1:]:
                    sc.note(t0, t1 - t0 + 0.1, p + 12, 100, STRINGS)
                    sc.note(t0, t1 - t0 + 0.1, p, 80, CHOIR)
                sc.note(t0, t1 - t0 + 0.1, CHORDS[c][0] - 12, 110, CELLO)
                sc.note(t0, t1 - t0, CHORDS[c][0] - 24, 100, BASS)
            t = a
            while t < b:
                sc.note(t, 0.1, 38, int(60 + 60 * (t - a) / max(0.1, b - a)), TIMP)
                t += 0.11
    # the hit: D major, everything, then it rings out (the picture has cut to black)
    for p in CHORDS["D"]:
        sc.note(final_hit, 2.6, p + 12, 118, STRINGS)
        sc.note(final_hit, 2.6, p, 100, CHOIR)
        sc.note(final_hit, 3.5, p + 12, 110, PIANO)
    sc.note(final_hit, 2.6, 38, 127, TIMP)
    sc.note(final_hit, 3.0, 26, 120, BASS)
    sc.note(final_hit, 3.0, 38, 120, CELLO)
    return sc


def render_score(sc: Score, work: Path, name: str, length: float) -> np.ndarray:
    mid = work / f"{name}.mid"
    sc.write(mid, PROGRAMS)
    wav = work / f"{name}.wav"
    import shutil
    if not (shutil.which("fluidsynth") and Path(SOUNDFONT).exists()):
        # no synth on this machine: a plainer built-in voice, so the episode still gets made
        print("  (music: fluidsynth or its soundfont isn't installed here; using the simple built-in sound)")
        return _simple_render(sc, length)
    subprocess.run(["fluidsynth", "-ni", "-g", "0.8", "-r", str(SR), "-F", str(wav), SOUNDFONT, str(mid)],
                   check=True, capture_output=True)
    with wave.open(str(wav)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        x = x.reshape(-1, w.getnchannels())
    n = int(length * SR)
    if len(x) < n:
        x = np.pad(x, ((0, n - len(x)), (0, 0)))
    return x[:n]


def _simple_render(sc: Score, length: float) -> np.ndarray:
    """Every note as soft additive tones with an envelope: a warm pad, not an orchestra."""
    n = int(length * SR)
    out = np.zeros(n, np.float32)
    on = {}
    for tick, kind, ch, a, b in sorted(sc.ev, key=lambda e: (e[0], e[1])):
        t = tick / sc.TPB
        if kind == 1:
            on[(ch, a)] = (t, b)
        elif kind == 0 and (ch, a) in on:
            t0, vel = on.pop((ch, a))
            i0, i1 = int(t0 * SR), min(n, int((t + 0.6) * SR))
            if i1 <= i0:
                continue
            tt = np.arange(i1 - i0) / SR
            f = 440.0 * 2 ** ((a - 69) / 12)
            tone = np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(4 * np.pi * f * tt) + 0.15 * np.sin(6 * np.pi * f * tt)
            dur = max(0.05, t - t0)
            env = np.minimum(1, tt / 0.04) * np.where(tt < dur, 1.0, np.exp(-(tt - dur) / 0.25)) * np.exp(-tt / 6)
            out[i0:i1] += (0.08 * vel / 127 * tone * env).astype(np.float32)
    peak = np.abs(out).max()
    if peak > 0.9:
        out *= 0.9 / peak
    return np.stack([out, out], axis=1)


def level(x: np.ndarray, target_db: np.ndarray, win: float = 1.2, max_gain_db: float = 30) -> np.ndarray:
    """Ride the score's loudness to a target curve (per sample, dBFS RMS), like a mixer's fader."""
    mono = x.mean(axis=1) if x.ndim == 2 else x
    k = int(win * SR)
    rms = np.sqrt(movavg(mono ** 2, k) + 1e-12)
    want = 10 ** (target_db / 20)
    g = np.minimum(want / np.maximum(rms, 1e-4), 10 ** (max_gain_db / 20))
    sm = int(0.4 * SR)
    g = movavg(g, sm)
    return x * (g[:, None] if x.ndim == 2 else g)


def sting_score(length: float) -> Score:
    """Short brand sting for the title card: low hit, D major piano chord, strings bloom."""
    sc = Score()
    for p in CHORDS["D"]:
        sc.note(0.0, length - 0.2, p + 12, 92, PIANO)
        sc.note(0.15, length - 0.4, p, 70, STRINGS)
    sc.note(0.0, 1.2, 38, 110, TIMP)
    sc.note(0.0, length - 0.3, 38, 90, CELLO)
    sc.ramp(0.15, length - 0.4, STRINGS, 50, 100)
    sc.ramp(length - 1.0, length - 0.2, STRINGS, 100, 0)
    return sc


def bed_score(length: float, swell_at: float | None = None) -> Score:
    """A quiet piano-and-strings bed (for under the closing words and the outro)."""
    sc = Score()
    span, t, k = 3.6, 0.0, 0
    progs = [["F", "C", "Dm", "Bb"], ["Dm", "Bb", "F", "C"], ["Bb", "F", "C", "Dm"], ["Gm", "Bb", "F", "C"]]
    sc.ramp(0, 4, STRINGS, 0, 70)
    while t < length - 0.5:
        ch = CHORDS[progs[(k // 8) % 4][k % 4]]
        d = min(span, length - t)
        for p in ch[1:4]:
            sc.note(t, d + 0.1, p, 50, STRINGS)
        sc.note(t, d + 0.1, ch[0] - 12, 46, CELLO)
        for i, p in enumerate([ch[2] + 12, ch[4] + 12, ch[3] + 12, ch[4] + 12]):
            if t + i * 0.9 < length - 0.4:
                sc.note(t + i * 0.9, 1.6, p, 54, PIANO)
        t += span
        k += 1
    if swell_at is not None:
        sc.ramp(swell_at, min(length, swell_at + 3), STRINGS, 70, 110)
    sc.ramp(max(0, length - 3), length, STRINGS, 100, 0)
    sc.ramp(max(0, length - 3), length, PIANO, 100, 0)
    return sc



# the mood a short's music follows: which chords, how fast the harmony moves, whether a pulse comes in
MOODS = {
    "lift":    {"prog": [["F", "C", "Dm", "Bb"], ["Bb", "F", "C", "C"]], "span": 3.0, "pulse": 0.75, "home": "F"},
    "tension": {"prog": [["Dm", "Bb", "Gm", "A"]], "span": 2.4, "pulse": 0.375, "home": "Dm"},
    "tender":  {"prog": [["F", "Dm", "Bb", "C"], ["Dm", "Bb", "F", "C"], ["Bb", "C", "F", "Dm"]], "span": 3.6, "pulse": None, "home": "F"},
}


ANSWER_GAP, ANSWER_EVERY = 0.5, 4.0     # seconds: the shortest pause the motif answers in, and how far apart


def story_score(length: float, peak_at: float, end_at: float, mood: str = "lift",
                gaps: list[tuple[float, float]] | None = None) -> Score:
    """Music that follows a short: sparse under the first lines, building toward the best line (peak_at),
    landing on the home chord with the last word (end_at) and breathing after it. It moves (the piano
    doubles its pace once the story turns, a low pulse comes in) but it never plays a tune of its own
    over the words: the voice stays the song. gaps: (start, seconds) of the pauses between the words. The same
    short piano motif answers in them, a step higher each time the story moves on: heard only when nobody speaks."""
    m = MOODS.get(mood) or MOODS["lift"]
    sc = Score()
    end_at = max(1.0, min(end_at, length))
    peak_at = min(max(peak_at, 2.0), end_at)
    t, k = 0.0, 0
    while t < end_at - 0.1:
        ch = CHORDS[m["prog"][(k // 4) % len(m["prog"])][k % 4]]
        d = min(m["span"], end_at - t)
        x = min(1.0, t / peak_at)                     # 0 -> 1 as the story builds
        for p in ch[1:4]:
            sc.note(t, d + 0.1, p, int(52 + 20 * x), STRINGS)
        sc.note(t, d + 0.1, ch[0] - 12, int(40 + 24 * x), CELLO)
        step = 0.75 if x < 0.45 else 0.375            # movement: the figure picks up once the story turns
        fig = [ch[2] + 12, ch[4] + 12, ch[3] + 12, ch[4] + 12]
        tt, n = t, 0
        while tt < t + d - 0.05:
            sc.note(tt, step * 1.8, fig[n % 4], int(55 + 12 * x) - (5 if n % 2 else 0), PIANO)
            tt += step
            n += 1
        if m["pulse"] and x >= 0.5:                   # a low pulse under the build, never under the first lines
            tt = t
            while tt < t + d - 0.05:
                sc.note(tt, m["pulse"] * 0.6, ch[0] - 12, int(38 + 30 * x), BASS)
                tt += m["pulse"]
        t += d
        k += 1
    said = -9.0
    for n, (g0, gd) in enumerate(g for g in gaps or [] if g[1] >= ANSWER_GAP):
        if g0 - said < ANSWER_EVERY or g0 + gd > end_at - 0.3:       # not in every pause, and not over the landing
            continue
        ch = CHORDS[m["prog"][(int(g0 / m["span"]) // 4) % len(m["prog"])][int(g0 / m["span"]) % 4]]
        x = min(1.0, g0 / peak_at)
        notes = [ch[2] + 12, ch[3] + 12, ch[4] + 12] if x < 0.6 else [ch[3] + 12, ch[4] + 12, ch[2] + 24]
        fit = max(2, min(3, int((gd - 0.1) / 0.22)))
        for j, p in enumerate(notes[-fit:]):
            sc.note(g0 + 0.08 + j * 0.22, 1.1, p, int(74 + 14 * x) + 3 * j, PIANO)
        said = g0
    sc.ramp(0, peak_at, STRINGS, 78, 104)       # present from the first line: a build needs somewhere to start
    # the landing: the home chord on the last word, held and swelling, then gone
    home, land = CHORDS[m["home"]], max(0.0, end_at - 0.05)
    hold = max(0.6, length - land + 0.3)
    for p in home[:4]:
        sc.note(land, hold, p, 72, STRINGS)
    sc.note(land, hold, home[0] - 12, 70, CELLO)
    sc.note(land, hold, home[0] - 12, 58, BASS)
    sc.note(land, 2.2, home[4] + 12, 64, PIANO)
    sc.ramp(land, min(length, land + 1.0), STRINGS, 100, 118)
    sc.ramp(max(land + 0.3, length - 0.9), length, STRINGS, 118, 0)
    sc.ramp(max(land + 0.3, length - 0.9), length, PIANO, 100, 0)
    return sc


PASSAGE = 45.0        # seconds: about how long the episode's music builds before it lands and starts again


def passages(sections: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """The chapters, (start, end, mood), long ones in equal parts of about PASSAGE seconds: music that built for
    ten minutes would never seem to move."""
    out = []
    for a, b, mood in sections:
        n = max(1, round((b - a) / PASSAGE))
        out += [(a + (b - a) * i / n, a + (b - a) * (i + 1) / n, mood) for i in range(n)]
    return out


def episode_score(length: float, sections: list[tuple[float, float, str]], gaps: list[tuple[float, float]] | None = None,
                  swell_at: float | None = None) -> Score:
    """Music that follows a whole episode: each chapter has its own mood, builds, and lands before the next one
    begins; after the last word it opens up into the outro."""
    sc = Score()

    def add(part: Score, at: float) -> None:
        k = sc.tick(at)
        sc.ev += [(tk + k, kind, ch, a, b) for tk, kind, ch, a, b in part.ev]
    for a, b, mood in passages(sections):
        d = b - a
        mine = [(g - a, n) for g, n in gaps or [] if a <= g < b - 2.0]
        add(story_score(d, 0.75 * d, max(1.0, d - 1.4), mood, mine), a)
    if swell_at is not None and length - swell_at > 1.0:
        add(bed_score(length - swell_at, swell_at=0.0), swell_at)
    return sc


def episode_curve(n: int, sections: list[tuple[float, float, str]], talk_end: float) -> np.ndarray:
    """The music's loudness under the talk, in dB per sample: each passage starts back and comes forward."""
    t = np.arange(n) / SR
    out = np.zeros(n, np.float32)
    for a, b, _ in passages(sections):
        on = (t >= a) & (t < min(b, talk_end))
        out[on] = -5.0 + 5.0 * np.clip((t[on] - a) / max(1.0, 0.75 * (b - a)), 0, 1)
    return out


# ---------- picture ----------

def letterbox_ass(total: float, bites_tl: list[tuple[float, dict]], words: list[dict], card_at: float) -> str:
    cream, black, red = ass_color(CREAM), ass_color(BLACK), ass_color(RED)
    from .brand import LETTERBOX
    bars = ass_color(LETTERBOX)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{DISPLAY_FONT},84,{cream},{red},{black},&H64000000,0,0,0,0,100,100,1,0,1,5,2,2,160,160,{BAR + 46},1
Style: KW,{DISPLAY_FONT},170,{cream},{cream},{black},&H64000000,0,0,0,0,100,100,2,0,1,7,3,2,120,120,{BAR + 70},1
Style: Box,Arial,10,{bars},{bars},{bars},{bars},0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    L = []
    # letterbox bars for the whole cold open (not over the title card)
    for y in (0, H - BAR):
        L.append(f"Dialogue: 3,{captions._ts(0)},{captions._ts(card_at)},Box,,0,0,0,,{{\\pos(0,{y})\\p1}}m 0 0 l {W} 0 {W} {BAR} 0 {BAR}{{\\p0}}")
    for n, (pos, b) in enumerate(bites_tl):
        # never before its own shot: a hair's overlap with the last caption makes the player stack them
        rel = [{**x, "s": max(pos, x["s"] - b["start"] + pos), "e": x["e"] - b["start"] + pos} for x in words
               if x["s"] >= b["start"] - 0.01 and x["e"] <= b["end"] + 0.01]
        end_t = pos + (b["end"] - b["start"])
        if n + 1 < len(bites_tl):
            end_t = min(end_t, bites_tl[n + 1][0])      # shots are whole frames: a line can end a hair after its own
        if b.get("kw"):                     # big keyword text in place of rolling captions
            keys = {k.lower(): v for k, v in b["kw"].items()}
            hits = [(x["s"], keys[re.sub(r"[^a-z']", "", x["w"].lower())]) for x in rel
                    if re.sub(r"[^a-z']", "", x["w"].lower()) in keys]
            for k, (st, txt) in enumerate(hits):
                en = hits[k + 1][0] if k + 1 < len(hits) else end_t
                L.append(f"Dialogue: 2,{captions._ts(st)},{captions._ts(en)},KW,,0,0,0,,"
                         f"{{\\fscx70\\fscy70\\t(0,120,\\fscx104\\fscy104)\\t(120,220,\\fscx100\\fscy100)}}{captions._clean(txt)}")
            continue
        from .shorts import phrases              # breaks where the phrases do, never on a dangling word
        pg = phrases(rel, max_words=5, max_chars=24)
        for k, page in enumerate(pg):
            stop = pg[k + 1][0]["s"] if k + 1 < len(pg) else end_t
            if b.get("calm"):                   # the whole phrase, still: nothing jumping over a quiet line
                txt = " ".join(captions._clean(y["w"]) for y in page)
                L.append(f"Dialogue: 1,{captions._ts(page[0]['s'])},{captions._ts(min(stop, page[-1]['e'] + 0.4))},"
                         f"Cap,,0,0,0,,{{\\fad(120,120)}}{txt}")
                continue
            for i, x in enumerate(page):
                st = page[0]["s"] if i == 0 else x["s"]
                en = page[i + 1]["s"] if i + 1 < len(page) else min(stop, page[-1]["e"] + 0.3)
                if en <= st:
                    continue
                txt = " ".join((r"{\c" + red + "&}" + captions._clean(y["w"]) + r"{\r}") if j == i
                               else captions._clean(y["w"]) for j, y in enumerate(page))
                pop = r"{\fscx90\fscy90\t(0,80,\fscx100\fscy100)}" if i == 0 else ""
                L.append(f"Dialogue: 1,{captions._ts(st)},{captions._ts(en)},Cap,,0,0,0,,{pop}{txt}")
    return head + "\n".join(L) + "\n"


def card_ass_title(lines: list[str], length: float, dark: bool = False) -> str:
    """The cold open lands on the episode's own title (brand line above it): one card, not two."""
    return card_ass("title", lines, length, dark)


def brand_card_ass(length: float) -> str:
    return captions.title_card_ass(W, H, length)


TITLE_SECONDS = 2.6      # the title card (was 3.4: five seconds without a word, counting the black before it)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.coldopen")
    ap.add_argument("video")
    ap.add_argument("--clips", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--audio")
    args = ap.parse_args(argv)

    clips = Path(args.clips)
    work = clips / ".work" / "coldopen"
    work.mkdir(parents=True, exist_ok=True)
    tr = json.loads((clips / "transcript.json").read_text())
    plan = json.loads(Path(args.plan).read_text())
    src = probe(Path(args.video))
    voice_src = voice_track(Path(args.video), clips, work, args.audio)[0]
    tr["words"] = real_edges(tr["words"], voice_src)
    bites = resolve_bites(plan["bites"], tr)
    from .plancheck import opening_halves
    halves = opening_halves(plan, bites, tr)
    if halves:
        raise SystemExit("Cold open not made. The plan puts words in the speaker's mouth:\n  - " + "\n  - ".join(halves))
    for b in bites:
        b["end"] = min(b["end"], len(voice_src) / SR, src.duration)

    # timeline
    tl, pos, sections = [], 0.0, []
    for b in bites:
        nf = round((b["end"] - b["start"]) * FPS)
        d = nf / FPS
        tl.append((pos, b, nf))
        sections.append((b.get("section", "A"), pos, pos + d + b.get("black", 0.0)))
        pos += d + b.get("black", 0.0)
    last_end = pos
    final_hit = tl[-1][0] + (tl[-1][2] / FPS) - 0.15      # under the last word's tail
    tail_black = min(2.0, max(0.1, float(plan.get("title_black") or 0.5)))   # a quick dip to black while the hit rings
    card_at = last_end + tail_black
    title_lines = plan.get("title_lines")
    # long enough to read once: the wait with nobody talking is where people leave
    card_len = min(5.0, max(1.6, float(plan.get("title_seconds") or TITLE_SECONDS)))
    total = card_at + card_len
    print(f"cold open: {len(bites)} lines, {card_at:.1f}s before the title card, {total:.1f}s in all")

    # merge neighbouring sections with the same name
    merged = []
    for name, a, b in sections:
        if merged and merged[-1][0] == name:
            merged[-1] = (name, merged[-1][1], b)
        else:
            merged.append((name, a, b))
    music_sections = [(n, a, b) for n, a, b in merged if n != "S"]

    # picture: each bite framed and (optionally) slowly pushed in
    samples = []
    for _, b, _ in tl:
        samples += track(src.path, b["start"] - 0.5, b["end"] + 0.5, fps=2)
    parts = []
    finish = show_grade(Path(args.video), clips)      # a calm bite also gets a lighter vignette: it's the same room
    black = work / "black.mp4"

    def black_clip(d, name):
        p = work / name
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}",
             "-frames:v", str(max(1, round(d * FPS))), *_encode_args(crf=18), str(p)])
        return p

    for i, (p0, b, nf) in enumerate(tl):
        fc = face_center(samples, b["start"], b["end"], src.width, src.height)
        frame = b.get("frame", "wide")
        cw, ch, x, y = crop_for(frame, fc, src.width, src.height, plan.get("keep_out"))
        out = work / f"bite{i:02d}.mp4"
        grade = {"mono": "hue=s=0,eq=contrast=1.14:brightness=-0.03,",
                 "warm": "eq=saturation=1.12,colorbalance=rs=0.05:gs=0.01:bs=-0.05,"}.get(b.get("grade"), "")
        if b.get("push"):
            # slow push-in from this framing to ~8% tighter, centred on the face
            z1 = 1.08
            cx, cy = x + cw / 2, y + ch * 0.45
            vf = (f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,"
                  f"zoompan=z='1+({z1}-1)*on/{nf}':x='iw/2-(iw/zoom/2)':y='(ih*0.42)-(ih*0.42/zoom)':d=1:s={W}x{H}:fps={FPS}")
        else:
            vf = f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos"
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{b['start']:.3f}", "-i", str(src.path),
             "-vf", f"fps={FPS}:start_time=0,{vf}{finish},{grade}vignette=PI/{9 if b.get('calm') else 5},setsar=1", "-frames:v", str(nf), "-an", *_encode_args(crf=17), str(out)])
        parts.append(out)
        if b.get("black"):
            parts.append(black_clip(b["black"], f"black{i:02d}.mp4"))
    parts.append(black_clip(tail_black, "tail.mp4"))
    card = work / "card.mp4"
    card_file = work / "card.ass"
    dark = bool(title_lines) and plan.get("title_card") == "dark"      # after a quiet last line: no lights coming on
    card_file.write_text(card_ass_title(title_lines, card_len, dark) if title_lines else brand_card_ass(card_len))
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={ffmpeg_color(BLACK if dark else CREAM)}:s={W}x{H}:r={FPS}",
         "-t", f"{card_len:.3f}", "-vf", f"ass='{_ass_path(card_file)}':fontsdir='{_ass_path(FONTS_DIR)}'",
         *_encode_args(crf=18), str(card)])
    parts.append(card)
    joined = work / "joined.mp4"
    concat(parts, joined)

    # sound: voice, booms, score, sting
    n = int(total * SR)
    voice = np.zeros(n, np.float32)
    fx = np.zeros(n, np.float32)
    bm = boom()
    for i, (p0, b, nf) in enumerate(tl):
        a = int(b["start"] * SR)
        seg = voice_src[a:a + int(nf / FPS * SR)].copy()
        f = int(0.02 * SR)
        seg[:f] *= np.linspace(0, 1, f)
        seg[-f:] *= np.linspace(1, 0, f)
        o = int(p0 * SR)
        voice[o:o + len(seg)] += seg
        if b.get("boom", True) and i > 0:
            o2 = max(0, o - int(0.02 * SR))
            m = min(len(bm), n - o2)
            fx[o2:o2 + m] += bm[:m] * 0.55
    voice = soften_s(polished(voice, work), SR)
    # normalise the voice to a broadcast level
    rms = np.sqrt(np.mean(voice[voice != 0] ** 2)) if np.any(voice) else 1
    voice *= 0.13 / max(rms, 1e-6)
    # a riser into the peak
    d_sec = [s for s in music_sections if s[0] == "D"]
    if d_sec:
        r_len = 2.4
        r = riser(r_len) * 0.22
        o = int((d_sec[0][1] - r_len) * SR)
        if o > 0:
            fx[o:o + len(r)] += r[:n - o]
    # the final boom on the hit
    o = int(final_hit * SR)
    m = min(len(bm), n - o)
    fx[o:o + m] += bm[:m] * 0.8

    score = render_score(compose(music_sections, card_at, final_hit), work, "score", card_at + 0.2)
    # mix the score like an editor would: present under the story, building through the rise
    target = np.full(len(score), -24.0)
    for name, a0, b0 in music_sections:
        ia, ib = int(a0 * SR), int(b0 * SR)
        if name == "A":
            target[ia:ib] = -23
        elif name == "B":
            target[ia:ib] = -25
        elif name == "L":
            target[ia:ib] = -21
        elif name == "C":
            target[ia:ib] = np.linspace(-22, -15, max(0, min(ib, len(target)) - ia))
        elif name == "D":
            target[ia:ib] = -13
    target[int(final_hit * SR):] = -11
    score = level(score, target)
    music = np.zeros((n, 2), np.float32)
    music[:len(score)] += score[:n]
    sting = render_score(sting_score(card_len), work, "sting", card_len)
    sting = sting / max(1e-6, np.sqrt(np.mean(sting ** 2))) * 10 ** (-17 / 20)
    o = int(card_at * SR)
    music[o:o + len(sting)] += sting[:n - o] * 1.1
    # silence where the plan says so (the hardest line), with short fades
    env = np.ones(n, np.float32)
    hard = {round(p0, 3) for p0, b, _ in tl if b.get("hardcut")}
    for name, a, b in merged:
        if name == "S":
            ia, ib = int(a * SR), int(b * SR)
            env[ia:ib] = 0
            f = int((0.03 if round(a, 3) in hard else 0.25) * SR)
            env[max(0, ia - f):ia] = np.minimum(env[max(0, ia - f):ia], np.linspace(1, 0, ia - max(0, ia - f)))
            env[ib:ib + f] = np.minimum(env[ib:ib + f], np.linspace(0, 1, len(env[ib:ib + f])))
    # duck the music under the voice (smoothed)
    vabs = np.abs(voice)
    k = int(0.15 * SR)
    venv = movavg(vabs, k)
    depth = np.full(n, 0.4, np.float32)
    for name, a0, b0 in merged:
        if name == "D":                       # keep the last line clear over the peak
            depth[int(a0 * SR):int(b0 * SR)] = 0.7
    duck = 1.0 - depth * np.clip(venv / 0.05, 0, 1)
    music = music * (env * duck)[:, None]
    # the black after the hit: let the score ring, then true silence before the card
    s0 = int((last_end + 0.25) * SR)
    s1 = int(card_at * SR)
    fade = np.linspace(1, 0.35, max(1, s1 - s0))
    music[s0:s1] *= fade[:, None]
    write_wav(work / "stem_music.wav", music.reshape(-1), channels=2)
    write_wav(work / "stem_voice.wav", voice)
    mix = music + (voice + fx)[:, None]
    mix = mix / max(1.0, np.abs(mix).max() / 0.95)
    wav = work / "mix.wav"
    write_wav(wav, mix.reshape(-1), channels=2)

    ass = work / "captions.ass"
    ass.write_text(letterbox_ass(total, [(p, b) for p, b, _ in tl], tr["words"], card_at))
    final = clips / "hook-cold-open.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(joined), "-i", str(wav),
         "-filter_complex", f"[0:v]ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[v];"
         "[1:a]loudnorm=I=-14:TP=-1.0:LRA=14,aresample=48000[a]",
         "-map", "[v]", "-map", "[a]", *finished_encode_args(), "-c:a", "aac", "-b:a", "192k",
         "-ar", "48000", "-movflags", "+faststart", "-t", f"{total:.3f}", str(final)])
    said = [{"w": x["w"], "s": round(x["s"] - b["start"] + p, 3), "e": round(x["e"] - b["start"] + p, 3), "bite": k}
            for k, (p, b, _) in enumerate(tl) for x in tr["words"] if x["s"] >= b["start"] - 0.01 and x["e"] <= b["end"] + 0.01]
    (clips / "coldopen-made.json").write_text(json.dumps({"words": said,"length": round(total, 2), "title_at": round(card_at, 2),
                                                     "title_card": bool(title_lines),
                                                     "lines": [b["text"] for _, b, _ in tl]}, indent=1))
    print(f"wrote {final}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
