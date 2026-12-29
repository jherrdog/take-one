"""Vertical shorts in the show's "human" style (the host, 2026-12-10).

The rule: keep it the host and the show's ethos (human, real; less preacher, more cool stuff),
at the standard of the best short-form creators for this kind of show. What that means here,
learned from tonight's research and his notes on the first trailer test ("too many close-ups
and weird angles", "no gizmos and gadgets", "keep it human, not AI looking"):

  * One steady, chest-up frame with his whole cap in it, like a person behind a camera.
    No zoom change on every cut. A very slow push (about 3-4 % over a thought) keeps it alive;
    a held, tighter frame only on the one or two lines that matter (plan "emphasis").
  * Jump cuts remove dead air, but a beat is kept after a finished sentence so it breathes.
  * Captions are calm: short phrases (2-4 words), clean sans, cream with a soft shadow,
    one key word in brand orange, a quick fade. No bounce, no per-word flashing.
  * No title card on top of his face: the first spoken line is the hook.
  * ONE THOUGHT, ONE LAYER OF WRITING (the host, 2026-12-18, after the first FYP shorts "drag on", read "like
    non sequiturs" and had "writing on top of writing"): a short is one continuous range of the recording that
    starts where the thought gets profound and stops where it ends, any length; never pieces from different
    moments. The only words on screen are the captions: the plan's "hook" is the post's title and the cover's
    words, never a headline box over the captions.
  * The full show badge sits steady in the top-right corner from the first frame (inside the
    apps' safe area, below their top icons).
  * Sound: phone-mic cleanup (rumble, hiss, harsh "s"), gentle compression, -14 LUFS.
  * A light, natural grade: a little contrast and warmth, nothing stylised.

Round 2 (2026-12-10, after studying Diary of a CEO, Lex Fridman, MrBeast and the three closest short-form
creators to the host: Wes Huff, Riley Brown, Jefferson Fisher):
  * (retired 2026-12-18: a hook headline box over the captions; see ONE THOUGHT above)
  * MUSIC THAT MOVES IT: the show's own composed music under every short (YouTube-safe), following the
    story: sparse at first, building to the best line, landing with the last word. It ducks under the
    words and breathes up in pauses, ~12 dB under the voice ("2/3 the video, 1/3 music"). Plan keys:
    "mood": "lift" (hopeful, default) | "tension" (unresolved, pulsing) | "tender" (soft, no pulse);
    "music_db" (+/- nudge); "music": "none" to drop it.
  * THE LAST WORD LANDS: at least END_BEAT s after it (their next words, if any, are faded, not cut mid-word).
  * "look": phone (calms a busy wall behind him) or studio (3300K basement); "voice": phone or mv7; hum notches.
  * Two cameras: camera B comes in on a new thought only, never for the first, emphasis or last line.

Plan fields used from a moments.json clip: start, end, title, hook (post title and cover words), drop_sentences, emphasis
(sentence ids for the held tighter frame), keywords (words to colour), launch (end tag),
broll ([{"at": sentence id or seconds, "video": path, "dur": s}]), look, voice, music, calm_wall.
"""
from __future__ import annotations

import copy
import json
import math
import re
import subprocess
from functools import lru_cache, partial
from pathlib import Path

import numpy as np

from .brand import DISPLAY_FONT, BODY_FONT, SHOW_NAME, LAUNCH_KICKER, BADGE, CREAM, BLACK, RED, FONTS_DIR, ass_color
from .media import VideoInfo, concat_line, file_key, room_look, run, text_key, together
from .reframe import track
from .transcribe import FILLERS
from .voice import soften_file, talk_gain_file

FPS = 30
W, H = 1080, 1920

# pacing
MAX_GAP = 0.42          # pauses longer than this are cut
LEAD, TAIL = 0.07, 0.16  # kept around words at a cut
SENTENCE_TAIL = 0.34    # kept after a finished sentence (a breath after a strong line)
MIN_PIECE = 0.35
FIRST_CAPTION = 0.6    # a first line said this soon is on screen from the first frame
MIN_PAGE = 0.5         # a caption page stays at least this long (else it's joined to a neighbour)

# framing (zoom 1.0 = the full height of a 16:9 source)
BASE_ZOOM = 1.0
PUSH = 0.035            # slow push over a long shot
EMPH_ZOOM = 1.14        # held tighter frame for an emphasis line
HEADROOM = 0.055        # space above the top of his cap, as a share of the frame height
SHORT_FACE = 0.27       # the face's share of a short's height at least (a far camera is cropped in to it)
MAX_ENLARGE = 1.35      # how far a short may be enlarged past the source's own detail to reach SHORT_FACE

# layout (1080x1920). Safe area: top ~200 px and bottom ~480 px are covered by app UI.
BADGE_SIZE = 150
BADGE_X, BADGE_Y = W - BADGE_SIZE - 56, 214
CAP_Y = 1335
TAG_Y = 1150
HOOK_Y = 1150


# ---------------------------------------------------------------- cutting

def _sentence_end(word: str) -> bool:
    return bool(re.search(r"[.?!]$", word))


HELD_LOOK = 1.8     # seconds at most: the laugh or look after a held line, when the line after it is left out


def segments(words: list[dict], start: float, end: float, drop=None,
             sentences: list[dict] | None = None, max_gap: float = MAX_GAP,
             end_hold: float = 0.0, held: list[tuple[float, float]] = ()) -> list[tuple[float, float]]:
    """Source ranges to keep: pauses over max_gap and dropped sentences are cut out,
    with a breath kept after finished sentences. A pause inside a `held` range plays whole.
    drop: sentence ids, and [start, end] seconds for a false start inside a sentence."""
    parts = [tuple(d) for d in drop or [] if isinstance(d, (list, tuple))]
    ids = {d for d in drop or [] if not isinstance(d, (list, tuple))}
    # a line's own words say where it is: the ends of words are measured from the sound (snug_words) and can sit
    # outside the transcript's rough times, which let the first word of a dropped line into a caption
    own = [(words[x["w0"]]["s"], words[x["w1"]]["e"]) if "w1" in x and x["w1"] < len(words) else (x["s"], x["e"])
           for x in sentences or [] if x["id"] in ids]
    dropped = [(a - 0.01, b + 0.01) for a, b in own] + parts
    # a word belongs to the piece when its middle is inside it (word times are rough at the edges);
    # the cut itself never starts more than 0.05 s before the piece, so a filler before it stays out
    keep = [w for w in words if start <= (w["s"] + w["e"]) / 2 <= end
            and not any(a <= (w["s"] + w["e"]) / 2 <= b for a, b in dropped)]
    if not keep:
        return [(start, end)]
    runs, cur = [], [keep[0]]
    for a, b in zip(keep, keep[1:]):
        if (b["s"] - a["e"] > max_gap and not any(x - 0.01 <= a["s"] and a["e"] <= y + 0.01 for x, y in held)) or any(a["e"] <= (x + y) / 2 <= b["s"] for x, y in dropped):
            runs.append(cur)
            cur = []
        cur.append(b)
    runs.append(cur)
    segs = []
    for i, r in enumerate(runs):
        tail = SENTENCE_TAIL if _sentence_end(r[-1]["w"]) else TAIL
        if i + 1 < len(runs):
            nxt = runs[i + 1][0]["s"] - LEAD
            # the breath after a line stops before a word that was cut out, or its start is heard (and captioned)
            cut = [w["s"] for w in words if r[-1]["e"] - 0.02 <= w["s"] < runs[i + 1][0]["s"] and w is not r[-1]]
            nxt = min([nxt] + [max(r[-1]["e"] + 0.02, c - 0.03) for c in cut])
            if cut and any(x - 0.01 <= r[-1]["s"] and r[-1]["e"] <= y + 0.01 for x, y in held):
                tail = min(HELD_LOOK, min(cut) - r[-1]["e"])      # a held line keeps its look, though the next line is left out
        else:   # the last line: hold on them for a beat (their reaction), never into their next words
            tail = end_hold or tail
            # the next word he says, even one that starts the instant this one ends (a drawn-out "And...")
            later = [w["s"] for w in words if w["s"] >= r[-1]["e"] - 0.02 and w["s"] > r[-1]["s"]]
            nxt = (min(later) - 0.08) if later else r[-1]["e"] + tail
        s0 = max(start - 0.05, r[0]["s"] - LEAD)
        # never open on the tail of a word that was left out (a trimmed "But" would still be heard
        # and captioned): start no earlier than the end of the word before
        before = [w["e"] for w in words if w["s"] < r[0]["s"] and w["e"] <= r[0]["s"] + 0.01]
        if before:
            s0 = max(s0, min(max(before), r[0]["s"]))
        e0 = min(r[-1]["e"] + tail, nxt)
        if not end_hold:
            e0 = min(e0, max(end, r[-1]["e"] + 0.03))   # never past the piece: what follows may be cut on purpose
        if segs and s0 < segs[-1][1]:
            s0 = segs[-1][1]
        if e0 - s0 >= MIN_PIECE or (e0 - s0 > 0.1 and len(r) >= 1):
            segs.append((s0, e0))
    return segs


# how long a cut pause may still run, by mood: a pause people feel is part of what's said (a heavy line needs
# its silence), so a 3 s pause is shortened to more than a 0.6 s one, never flattened to the same beat
PAUSE_MAX = {"tender": 0.95, "tension": 0.75, "lift": 0.55}
PAUSE_SHARE = 0.2       # of every second over max_gap, this much is kept


HELD_SILENCE = 1.0      # seconds: a pause this long inside a held line is played without music
QUIET_SHARE = 0.25      # of a short's length, all its shortened pauses together at most: each can feel right and still add up to a drag
POSE_MATCH = 1.2        # mean grey-level difference (0-255) of the whole small picture above which a cut shows


def pose_frames(sources, lo: float, hi: float, fps: int = 15, keep: Path | None = None):
    """Small grey frames of the recording between lo and hi: {frame number at `fps`: picture}. keep: a folder to
    save them in, so the next edit of the same stretch doesn't read the recording again."""
    from .media import gray_frames
    out = {}
    f = None
    if keep:
        f = Path(keep) / ("pose-" + "+".join(f"{file_key(v.path)}@{off:.3f}" for v, off in sources)
                          + f"-{lo:.1f}-{hi:.1f}-{fps}.npz")
        try:
            with np.load(f) as z:
                return {int(k): p.astype(np.float32) for k, p in zip(z["k"], z["p"])}
        except (OSError, ValueError, KeyError):
            pass
        lo, hi = lo - 0.1, hi + 0.1                      # the name is rounded: cover what it covers
    for v, off in sources:
        a, b = max(lo, off), min(hi, off + v.duration)
        if b - a < 0.2:
            continue
        for t, g in gray_frames(v.path, a - off, b - a, fps, width=160):
            out[round((t + off) * fps)] = np.asarray(g, np.float32)
    if f and out and len({p.shape for p in out.values()}) == 1:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".part.npz")
        np.savez(tmp, k=np.array(list(out)), p=np.stack([p.astype(np.uint8) for p in out.values()]))
        tmp.replace(f)
    return out


def snug_words(words: list[dict], audio: Path, offset: float, t0: float, t1: float) -> list[dict]:
    """The words of [t0, t1] with their edges moved in to where the voice really starts and stops. A transcript
    stretches a word into the silence beside it (a second is common), so the pauses can't be seen, or shortened.
    Edges only ever move inward, and a word with no clear sound of its own is left as it was."""
    import subprocess
    a = max(0.0, t0 + offset)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{t1 - t0 + 1:.3f}", "-i", str(audio), "-ac",
                          "1", "-ar", "8000", "-af", "highpass=f=90", "-f", "f32le", "-"], capture_output=True).stdout
    return snug_to(words, np.frombuffer(raw[:len(raw) // 4 * 4], np.float32), a - offset, t0, t1)


def snug_to(words: list[dict], x: np.ndarray, start: float, t0: float, t1: float) -> list[dict]:
    """snug_words on sound already in hand: x at 8000 Hz, beginning at `start` on the words' clock."""
    offset, a = 0.0, start
    k = 80                                               # 10 ms
    n = len(x) // k
    if n < 100:
        return words
    r = 20 * np.log10(np.sqrt((x[:n * k].reshape(n, k) ** 2).mean(1)) + 1e-9)
    r = np.convolve(r, np.ones(3) / 3, "same")
    top, floor = np.percentile(r, 92), np.percentile(r, 4)
    loud = r > max(top - 32, floor + 8)                  # quiet consonants still count as voice
    out = []
    for w in words:
        i, j = int((w["s"] + offset - a) * 100), int(np.ceil((w["e"] + offset - a) * 100))
        if w["s"] < t0 or w["e"] > t1 or j - i < 12 or i < 0 or j > n:
            out.append(w)
            continue
        on = np.flatnonzero(loud[i:j])
        if len(on) < 5:
            out.append(w)
            continue
        out.append({**w, "s": max(w["s"], round(w["s"] + on[0] / 100 - 0.03, 3)),
                    "e": min(w["e"], round(w["s"] + (on[-1] + 1) / 100 + 0.05, 3))})
    return _claim_voice(_without_pause(out, loud, a, t0, t1), words, r > top - 14, a, t0, t1)


SWALLOWED = 0.35     # seconds of silence inside one word that make it two moments: no word has that much


def _without_pause(words: list[dict], loud: np.ndarray, a: float, t0: float, t1: float) -> list[dict]:
    """A transcript can stretch a word over the pause beside it ("I'm a ... full-time": an "a" a second long).
    Cutting that pause then took the word out of the caption while it was still heard. The word goes to the side with
    more voice, and the sound on the other side belongs to its neighbour."""
    out = [dict(w) for w in words]
    for n, w in enumerate(out):
        i, j = int(round((w["s"] - a) * 100)), int(round((w["e"] - a) * 100))
        if w["s"] < t0 or w["e"] > t1 or j - i < SWALLOWED * 100 or i < 0 or j > len(loud):
            continue
        on = np.flatnonzero(loud[i:j])
        if len(on) < 5:
            continue
        gaps = np.diff(on)
        g = int(np.argmax(gaps))
        if gaps[g] < SWALLOWED * 100:
            continue
        left_end = round(w["s"] + float(on[g] + 1) / 100 + 0.05, 3)
        right_start = round(w["s"] + float(on[g + 1]) / 100 - 0.03, 3)
        if g + 1 > len(on) - g - 1:                         # more voice before the pause
            if n + 1 < len(out) and out[n + 1]["s"] - w["e"] < 0.1:
                out[n + 1]["s"] = right_start
            w["e"] = left_end
        else:
            if n and w["s"] - out[n - 1]["e"] < 0.1:
                out[n - 1]["e"] = left_end
            w["s"] = right_start
    return out


def has_pitch(y: np.ndarray, sr: int = 8000) -> bool:
    """Is this a voice, not a chair, a bump or a breath? Every word has a vowel, and a vowel repeats itself
    80 to 400 times a second; a rustle doesn't. Tuned on 419 real words (29 missed: short or mumbled ones) and the loudest
    noises between them, so a "no" is a guess: callers still name the sound."""
    y = np.convolve(np.convolve(y, np.ones(4) / 4, "same"), np.ones(4) / 4, "same")     # the vowel, not the hiss
    n, hits = int(0.04 * sr), 0
    for i in range(0, len(y) - n - sr // 80, n // 2):
        a = y[i:i + n] - y[i:i + n].mean()
        best = 0.0
        for lag in range(sr // 400, sr // 80 + 1):
            b = y[i + lag:i + lag + n]
            b = b - b.mean()
            best = max(best, float(np.dot(a, b)) / (float(np.linalg.norm(a) * np.linalg.norm(b)) + 1e-12))
        hits += best > 0.6
    return hits >= 2


def lost_voice(segs: list[tuple[float, float]], words: list[dict], left_out: list[tuple[float, float]],
               x: np.ndarray, start: float) -> list[dict]:
    """The recording held against the edit: clear voice inside a cut that no left-out line explains. x at 8000 Hz,
    beginning at `start`. "word" is False for a sound that is probably a chair or a bump. It doesn't trust the transcript's word times (a word cut out by mistake is one the
    transcript has in the wrong place), only names the words nearest to what was lost."""
    k = 80
    n = len(x) // k
    if n < 100:
        return []
    r = 20 * np.log10(np.sqrt((x[:n * k].reshape(n, k) ** 2).mean(1)) + 1e-9)
    r = np.convolve(r, np.ones(3) / 3, "same")
    t = start + np.arange(n) / 100
    voice = (r > np.percentile(r, 92) - 16) & (t > segs[0][0]) & (t < segs[-1][1])
    for a, b in segs:                                       # a cut's own edges may clip the end of a sound
        voice &= ~((t >= a - 0.06) & (t <= b + 0.06))
    for a, b in left_out:
        voice &= ~((t >= a - 0.35) & (t <= b + 0.35))
    on = np.flatnonzero(voice)
    out = []
    for q in np.split(on, np.flatnonzero(np.diff(on) > 6) + 1) if len(on) else []:
        if len(q) < 12:                                     # a click, a breath
            continue
        a, b = float(t[q[0]]), float(t[q[-1]]) + 0.01
        near = [w["w"] for w in words if w["e"] > a - 2 and w["s"] < b + 1.2]
        out.append({"at": round(a, 2), "length": round(b - a, 2), "near": " ".join(near)[:60],
                    "word": has_pitch(x[max(0, int((a - start - 0.02) * 8000)):int((b - start + 0.04) * 8000)])})
    return out


def _claim_voice(out: list[dict], words: list[dict], voice: np.ndarray, a: float, t0: float, t1: float) -> list[dict]:
    """Clear voice between two words belongs to a word. A transcript can put a word early, on the tail of the one
    before a long pause ("how should I ... pause?"), and the real word would then be cut out as silence."""
    out = list(out)
    for i in range(len(out) - 1):
        w, nx = out[i], out[i + 1]
        lo, hi = w["e"], nx["s"]
        if w["s"] < t0 or nx["e"] > t1 or hi - lo < 0.25:
            continue
        on = np.flatnonzero(voice[max(0, int((lo + 0.05 - a) * 100)):max(0, int((hi - 0.05 - a) * 100))])
        runs = [q for q in np.split(on, np.flatnonzero(np.diff(on) > 5) + 1) if len(q) >= 10]
        if not runs:                                     # a click or a breath, not a word
            continue
        on = np.concatenate(runs)
        b0, b1 = lo + 0.05 + on[0] / 100 - 0.03, min(hi, lo + 0.05 + (on[-1] + 1) / 100 + 0.05)
        if b0 - lo > 0.3 and i and words[i]["s"] - words[i - 1]["e"] < 0.05 and out[i - 1]["s"] >= t0:
            out[i - 1] = {**out[i - 1], "e": w["e"]}     # what this word sat on was the end of the word before it
            out[i] = {**w, "s": round(float(b0), 3), "e": round(float(b1), 3)}
        else:
            out[i] = {**w, "e": round(float(b1), 3)}
    return out


def breathe(segs: list[tuple[float, float]], words: list[dict], cap: float, frames: dict | None = None,
            max_gap: float = MAX_GAP, fps: int = 15, turn: float = 0.0) -> list[tuple[float, float]]:
    """Give each shortened pause a length that follows the real one, and put the cut where the speaker's pose
    is most alike on both sides (the pause is longer than what's kept, so there is room to choose): the jump
    is hard to see, without a zoom or an effect to hide it. Where words were left out, a finished sentence gets up to
    `turn` seconds before the next thought, from the speaker's own silence on either side (0: those cuts stay)."""
    out = [tuple(x) for x in segs]
    # how much shorter every pause must be for the whole to stay under QUIET_SHARE (the longest give the most)
    kept = []
    for (a0, a1), (b0, b1) in zip(segs, segs[1:]):
        le = max((w["e"] for w in words if a0 <= (w["s"] + w["e"]) / 2 <= a1), default=a1)
        ns = min((w["s"] for w in words if b0 <= (w["s"] + w["e"]) / 2 <= b1), default=b0)
        kept.append(min(cap, LEAD + TAIL + PAUSE_SHARE * max(0.0, ns - le - max_gap), ns - le))
    talk = sum(b - a for a, b in segs)
    while len(kept) >= 4 and cap > 0.3 and sum(min(k, cap) for k in kept) > QUIET_SHARE * talk:
        cap -= 0.05
    for i in range(len(out) - 1):
        (a0, a1), (b0, b1) = out[i], out[i + 1]
        before = [w for w in words if a0 <= (w["s"] + w["e"]) / 2 <= a1]
        after = [w for w in words if b0 <= (w["s"] + w["e"]) / 2 <= b1]
        if not before or not after:
            continue
        last, nxt = max(before, key=lambda w: w["e"]), min(after, key=lambda w: w["s"])
        le, ns = last["e"], nxt["s"]
        gone = [w for w in words if le - 0.01 <= (w["s"] + w["e"]) / 2 <= ns + 0.01 and w is not last and w is not nxt]
        if gone:
            if turn and _sentence_end(last["w"]):
                out[i], out[i + 1] = _turn(out[i], out[i + 1], le, ns, min(w["s"] for w in gone),
                                           max(w["e"] for w in gone), turn, frames or {}, fps)
            continue
        gap = ns - le
        base = LEAD + (SENTENCE_TAIL if _sentence_end(last["w"]) else TAIL)
        keep = min(max(base, min(cap, base + PAUSE_SHARE * max(0.0, gap - max_gap))), gap)
        if gap - keep < 0.12:                       # nothing worth cutting: play it as it was said
            out[i], out[i + 1] = (a0, ns - LEAD), (ns - LEAD, b1)
            continue
        best = None
        for k in np.arange(keep - 0.1, keep + 0.101, 1 / fps):
            for lead in np.arange(LEAD, max(LEAD, k - 0.12) + 1e-6, 1 / fps):
                t1, t2 = le + (k - lead), ns - lead
                if t2 - t1 < 0.08 or k > gap:
                    continue
                seen = 0.0
                cost = abs(k - keep) * 4 + abs(lead - 0.12)      # without pictures: keep the beat after the words
                fa, fb = (frames or {}).get(round(t1 * fps)), (frames or {}).get(round(t2 * fps))
                if fa is not None and fb is not None:
                    d = np.abs(fa - fb)
                    seen = float(d.mean())
                    cost += float(d.mean()) + 0.15 * float(np.percentile(d, 98))
                if best is None or cost < best[0]:
                    best = (cost, t1, t2, seen)
        if best and best[3] > POSE_MATCH and gap - keep < 0.5:
            # hands or head on the move all through a shortish pause: no cut would hide, so let it play
            out[i], out[i + 1] = (a0, ns - LEAD), (ns - LEAD, b1)
        elif best:
            out[i], out[i + 1] = (a0, best[1]), (best[2], b1)
    return out


def _turn(a: tuple, b: tuple, le: float, ns: float, g0: float, g1: float, want: float, frames: dict,
          fps: int) -> tuple[tuple, tuple]:
    """A breath between two thoughts that had words between them (g0..g1, left out): `want` seconds of the speaker's
    own silence, or what there is of it, split where the picture matches best. Never less than was there."""
    clear = 0.12                                       # stay this far from the left-out words
    after = max(a[1] - le, min(want, g0 - clear - le))
    before = max(ns - b[0], min(want, ns - g1 - clear))
    total = min(want, after + before)
    if total <= (a[1] - le) + (ns - b[0]) + 0.05:
        return a, b
    best = None
    for tail in np.arange(max(a[1] - le, total - before), min(after, total - (ns - b[0])) + 1e-6, 1 / fps):
        t1, t2 = le + tail, ns - (total - tail)
        fa, fb = frames.get(round(t1 * fps)), frames.get(round(t2 * fps))
        cost = 0.0 if fa is None or fb is None else float(np.abs(fa - fb).mean())
        cost -= 0.5 * min(tail, 0.5)                   # the beat belongs after the thought that just ended
        if best is None or cost < best[0]:
            best = (cost, t1, t2)
    return ((a[0], best[1]), (best[2], b[1])) if best else (a, b)


def stretches(ids, sents: dict[int, dict]) -> list[tuple[float, float]]:
    """Listed sentences as (start, end) ranges. Lines that follow each other are one range: the pause between them
    belongs to it too, or the picture would leave and come back in the gap. [start, end] in seconds is part of a line."""
    out: list[tuple[float, float]] = []
    last = None
    parts = [(float(i[0]), float(i[1])) for i in ids or [] if isinstance(i, (list, tuple)) and len(i) == 2]
    for i in sorted({i for i in ids or [] if not isinstance(i, (list, tuple)) and i in sents}):
        s, e = sents[i]["s"], sents[i]["e"]
        if out and last == i - 1:
            out[-1] = (out[-1][0], e)
        else:
            out.append((s, e))
        last = i
    return sorted(out + parts)


def shots_for(segs: list[tuple[float, float]], emph: list[tuple[float, float]]) -> list[dict]:
    """Split kept pieces at emphasis-line edges; each shot gets a framing."""
    out = []
    for s0, e0 in segs:
        cuts = {s0, e0}
        for a, b in emph:
            for t in (a - 0.04, b + 0.12):
                if s0 + 0.8 < t < e0 - 0.8:
                    cuts.add(t)
        pts = sorted(cuts)
        for a, b in zip(pts, pts[1:]):
            mid = (a + b) / 2
            is_emph = any(x - 0.1 <= mid <= y + 0.2 for x, y in emph)
            out.append({"s": a, "e": b, "emph": is_emph})
    # merge tiny shots into their neighbour
    merged = []
    for sh in out:
        if merged and sh["e"] - sh["s"] < 0.5 and merged[-1]["e"] == sh["s"]:
            merged[-1]["e"] = sh["e"]
        else:
            merged.append(sh)
    return merged


# ---------------------------------------------------------------- framing

def _face_stats(samples, lo: float, hi: float):
    pts = [d for t, d in samples if lo - 0.3 <= t <= hi + 0.3 and d]
    allp = [d for _, d in samples if d]
    if pts and len(pts[0]) > 3:        # several people: frame whoever talks most in this shot
        pid = max({d[3] for d in pts}, key=lambda q: sum(1 for d in pts if d[3] == q))
        pts = [d for d in pts if d[3] == pid]
        allp = [d for d in allp if d[3] == pid]
    if len(allp) >= 5:
        mx = float(np.median([d[0] for d in allp]))
        pts = [d for d in pts if abs(d[0] - mx) < 0.15] or pts
    if not pts:
        pts = allp
    if not pts:
        return 0.5, 0.33, 0.2
    return tuple(float(np.median([d[i] for d in pts])) for i in range(3))


def split_at_speakers(shots: list[dict], samples, min_len: float = 1.0) -> list[dict]:
    """Cut a shot where the talker changes, so each piece frames the person speaking."""
    changes, last = [], None
    for t, d in samples:
        if d and len(d) > 3:
            if last is not None and d[3] != last:
                changes.append(t)
            last = d[3]
    out = []
    for sh in shots:
        cuts = [c for c in changes if sh["s"] + min_len <= c <= sh["e"] - min_len]
        a = sh["s"]
        for c in cuts + [sh["e"]]:
            if c - a >= 0.3:
                out.append({**sh, "s": a, "e": c})
                a = c
        if a < sh["e"] and out and out[-1]["e"] < sh["e"]:
            out[-1]["e"] = sh["e"]
    return out or shots


def _several_people(path: Path, lo: float, hi: float) -> bool:
    """A quick look (6 frames): are two or more people in this camera's shot?"""
    from .media import gray_frames
    from .reframe import all_faces
    n = []
    for _, g in gray_frames(path, lo, max(0.5, hi - lo), 6 / max(0.5, hi - lo), width=640):
        n.append(len(all_faces(g)))
    return bool(n) and float(np.median(n)) >= 2


def clusters(segs: list[tuple[float, float]], apart: float = 10.0) -> list[tuple[float, float]]:
    """The stretches of the recording a set of pieces really uses: what lies in a long gap between them is never
    scanned (a first line from a minute earlier used to cost a scan of the whole minute)."""
    out: list[tuple[float, float]] = []
    for a, b in sorted(segs):
        if out and a - out[-1][1] <= apart:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _cached_track(path: Path, lo: float, hi: float, cdir: Path, words: list[dict] | None = None):
    """Face samples, cached next to the work files: re-editing a short doesn't re-scan the video."""
    said = [(w["w"], w["s"], w["e"]) for w in words or [] if lo - 1 <= w["s"] <= hi + 1]      # who's talking decides whose face
    key = cdir.parent / "faces" / f"{file_key(path)}-{lo:.2f}-{hi:.2f}-{text_key('faces', said)}.json"
    if key.exists():
        return [(t, tuple(d) if d else None) for t, d in json.loads(key.read_text())]
    tr = None
    if _several_people(path, lo, hi):
        from .reframe import speaker_samples, track_people
        tp = track_people(path, lo, hi)
        if tp["people"]:
            tr = speaker_samples(tp, words)
    if tr is None:
        tr = track(path, lo, hi)
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps([(t, list(d) if d else None) for t, d in tr]))
    return tr


CLOSE_MOST = 0.33      # the face's share of the height a held line may reach (the check minds from 0.36, and they lean in)


def emphasis_room(near: float, zoom: float, push: float) -> tuple[float, float]:
    """The held frame's zoom and the slow push, cut to what a close camera leaves. near: the face's share of the
    height with nothing cropped away."""
    if near <= SHORT_FACE:                           # a far camera is cropped in to SHORT_FACE: the plan's zoom fits
        return zoom, push
    return max(1.0, min(zoom, CLOSE_MOST / near)), min(push, 0.02) if near > 0.32 else push


def window(samples, t0: float, t1: float, vid: VideoInfo, zoom: float, base_cx: float,
           headroom: float = HEADROOM, face: float | None = None, least: float = 0.0) -> dict:
    """Crop window in source pixels: centred on his face, cap fully in frame with headroom. A camera set far
    back (the face small in the frame) is cropped in to SHORT_FACE, up to a little past the source's detail."""
    cx, cy, fh = _face_stats(samples, t0, t1)
    if any(d for _, d in samples):                   # a real face (not the no-face default)
        room = max(1.0, vid.height / H) * MAX_ENLARGE   # a little past the source's own size: a phone screen doesn't show it
        # an emphasis line (zoom > 1) is closer than whatever the normal framing came to, not than the whole picture:
        # on a far camera both used to land on the same crop, and the line got no framing of its own
        zoom = max(1.0, min(SHORT_FACE / fh, room)) * max(1.0, zoom)   # face share of the crop's height = fh x zoom
        if face:                                       # a second camera shows the face at the main one's size
            zoom = max(BASE_ZOOM, least, min(face / fh, room))
    ch = vid.height / zoom
    cw = ch * 9 / 16
    if cw > vid.width:
        cw = vid.width / zoom
        ch = cw * 16 / 9
    cw, ch = int(cw) // 2 * 2, int(min(ch, vid.height)) // 2 * 2
    # stay locked on the clip's usual position unless he has clearly moved
    if abs(cx - base_cx) * vid.width < cw * 0.10:
        cx = base_cx
    x = float(np.clip(cx * vid.width - cw / 2, 0, vid.width - cw))
    cap_top = (cy - fh * 1.05) * vid.height           # the face box stops at the brow; the cap sits above
    y = float(np.clip(cap_top - headroom * ch, 0, vid.height - ch))
    eye_y = (cy - fh * 0.12) * vid.height
    return {"x": x, "y": y, "w": cw, "h": ch, "px": float(np.clip((cx * vid.width - x) / cw, 0, 1)),
            "py": float(np.clip((cap_top - y) / ch, 0, 1)), "eye": (eye_y - y) / ch,
            "fx": (cx * vid.width - x) / cw, "fy": (cy * vid.height - y) / ch, "fh": fh * vid.height / ch}


BADGE_GAP = 14          # clear space kept between the head and the badge, in px
BADGE_SLIDE = 0.10      # the furthest the picture slides over for it, as a share of the frame's width
FACE_WIDE = 0.76        # a face box's width for its height


def clear_badge(win: dict, samples, spans: list[tuple[float, float]], vid: VideoInfo, grow: float = 1.0) -> dict:
    """Slide the crop so a head beside the badge stays clear of it, all through the short (spans: the shots on this
    camera), as far as the picture's own width and the far side of the frame allow. grow: the push at its end."""
    right, left = [], []
    for t, d in samples:
        if not d or not any(a <= t <= b for a, b in spans):
            continue
        fh = d[2] * vid.height / win["h"] * H * grow
        fx = W / 2 + ((d[0] * vid.width - win["x"]) / win["w"] * W - W / 2) * grow
        fy = H / 2 + ((d[1] * vid.height - win["y"]) / win["h"] * H - H / 2) * grow
        left.append(fx - fh * FACE_WIDE / 2)
        if fy - 0.9 * fh < BADGE_Y + BADGE_SIZE and fy + fh / 2 > BADGE_Y:      # as high as the badge
            right.append(fx + fh * FACE_WIDE / 2)
    if not right:
        return win
    over = float(np.percentile(right, 97)) - (BADGE_X - BADGE_GAP)
    room = float(np.percentile(left, 3)) - 40
    px = min(over, room, BADGE_SLIDE * W, (vid.width - win["w"] - win["x"]) / win["w"] * W)
    if px < 4:
        return win
    by = px / W
    return {**win, "x": win["x"] + by * win["w"], "fx": win["fx"] - by, "px": float(np.clip(win["px"] - by, 0, 1))}


def person_mask(win: dict, out: Path, z1: float = 1.0) -> Path:
    """A soft head-and-shoulders matte (white = him) in the output frame, from the face box.
    Very wide feather on purpose: it only steers a gentle wall treatment, it never cuts him out."""
    from PIL import Image, ImageDraw, ImageFilter
    zm = 1 + (z1 - 1) / 2                       # halfway through the push
    # the detector's box is about twice his brow-to-chin height; u = brow to chin, in output pixels
    u = win["fh"] * H * zm * 0.53
    fx, fy = win["fx"] * W, win["fy"] * H
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    d.ellipse([fx - 1.0 * u, fy - 1.45 * u, fx + 1.0 * u, fy + 0.85 * u], fill=255)     # head + cap brim
    d.polygon([(fx - 0.55 * u, fy + 0.5 * u), (fx + 0.55 * u, fy + 0.5 * u),             # neck, shoulders, chest
               (fx + 1.7 * u, fy + 1.05 * u), (fx + 1.95 * u, H), (fx - 1.95 * u, H), (fx - 1.7 * u, fy + 1.05 * u)],
              fill=255)
    im = im.filter(ImageFilter.GaussianBlur(float(max(24, u * 0.16))))
    im.save(out)
    return out


# how much the wall behind him is calmed (phone footage in a busy room; the studio needs none)
WALL_SAT, WALL_DIM = 0.5, 0.86


def render_shot(vid: VideoInfo, src_t: float, n_frames: int, win: dict, z1: float, out: Path,
                grade: str, calm_wall: bool = False, z0: float = 1.0) -> None:
    """One shot: crop the window, then a slow eased push (zoom 1 -> z1, anchored at the top of
    his cap and the middle of his face so nothing ever gets cut), scaled to 1080x1920."""
    n = max(1, n_frames)
    if z1 <= 1.0005:
        zexpr = "1"
    else:
        zexpr = f"{z0:.5f}+{z1 - z0:.5f}*(on/{n})"   # linear push: steady, like a slider
    px, py = win["px"], win["py"]
    # zoompan moves in whole input pixels: give it ~1.6x the output size so a slow push is smooth
    k = max(1.0, 1.6 * W / win["w"])
    up_w, up_h = int(win["w"] * k) // 2 * 2, int(win["h"] * k) // 2 * 2
    vf = (f"{vid.look + ',' if vid.look else ''}fps={FPS}:start_time=0,crop={win['w']}:{win['h']}:{win['x']:.0f}:{win['y']:.0f},"
          f"scale={up_w}:{up_h}:flags=bicubic,"
          f"zoompan=z='{zexpr}':x='{px:.4f}*(iw-iw/zoom)':y='{py:.4f}*(ih-ih/zoom)':d=1:s={W}x{H}:fps={FPS},"
          f"setsar=1{grade}")
    if calm_wall:
        mask = person_mask(win, out.with_suffix(".mask.png"), z1)
        fc = (f"[0:v]{vf},format=gbrp,split[fg0][bg0];"
              f"[bg0]hue=s={WALL_SAT},colorchannelmixer=rr={WALL_DIM}:gg={WALL_DIM}:bb={WALL_DIM}[bg];"
              f"[1:v]format=gray,scale={W}:{H}[m];[fg0]format=gbrap[fga0];[fga0][m]alphamerge[fg];"
              f"[bg][fg]overlay=format=auto:shortest=1,format=yuv420p[v]")
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, src_t):.3f}", "-i", str(vid.path),
             "-loop", "1", "-i", str(mask), "-filter_complex", fc, "-map", "[v]",
             "-frames:v", str(n), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
             "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)])
        return
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, src_t):.3f}", "-i", str(vid.path),
         "-vf", vf, "-frames:v", str(n), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
         "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)])


SPLIT_AT = 720                      # a split shot: the place above this line, the host's face under it (high enough
                                    # that the captions land on the chest, not on the neck and the microphone)
SPLIT_FACE = 290                    # the face's height (brow to chin) in a split's lower half, clear of the captions


def shot_name(job) -> str:
    """A shot's file is named for everything that makes it (recording, moment, crop, push, colour, this code), so
    fixing one thing in a short renders only the shots that changed. job: a partial, its `out` still None."""
    import hashlib
    of = [file_key(a.path) for a in job.args if isinstance(a, VideoInfo)] + [file_key(Path(__file__))]
    return "shot-" + hashlib.sha1(repr((job.func.__name__, job.args, of)).encode()).hexdigest()[:16] + ".mp4"


def make_shot(job, out: Path) -> None:
    """Run a shot's job into `out`. It gets its name only when it's whole: a stopped render is never used again."""
    part = out.with_name(out.stem + ".part.mp4")
    job.func(*(part if a is None else a for a in job.args))
    part.replace(out)


def split_views(place: tuple, host: tuple, stats: tuple, place_at: float) -> tuple[tuple, tuple]:
    """Crops (w, h, x, y) for a split shot. place, host: (width, height) of each camera's picture. stats: the
    host's face there (x, y, height, 0 to 1). place_at: which part of the place to keep when it's too wide (0 left, 1 right)."""
    pw, ph = place
    w = min(pw, ph * W / SPLIT_AT)
    top = (int(w) // 2 * 2, int(w * SPLIT_AT / W) // 2 * 2, int((pw - w) * min(1.0, max(0.0, place_at))), 0)
    hw, hh = host
    cx, cy, fh = stats
    h = min(hh, max(0.2 * hh, fh * hh * (H - SPLIT_AT) / SPLIT_FACE))
    w = min(hw, h * W / (H - SPLIT_AT))
    h = w * (H - SPLIT_AT) / W
    x = min(max(0.0, cx * hw - w / 2), hw - w)
    y = min(max(0.0, (cy - fh * 1.05) * hh - 0.02 * h), hh - h)
    return top, (int(w) // 2 * 2, int(h) // 2 * 2, int(x), int(y))


def render_split(place: VideoInfo, t_place: float, host: VideoInfo, t_host: float, n_frames: int, stats: tuple,
                 place_at: float, out: Path, grade: str) -> None:
    """Two cameras at the same moment: the whole place on top, the host's face below. The picture is full, with
    nothing black, and a stranger sees both what's shown and who's showing it."""
    n = max(1, n_frames)
    views = split_views((place.width, place.height), (host.width, host.height), stats, place_at)
    fc = ""
    for k, (v, (w, h, x, y), oh) in enumerate(zip((place, host), views, (SPLIT_AT, H - SPLIT_AT))):
        fc += (f"[{k}:v]{v.look + ',' if v.look else ''}fps={FPS}:start_time=0,crop={w}:{h}:{x}:{y},"
               f"scale={W}:{oh}:flags=lanczos,setsar=1,format=yuv420p[p{k}];")
    fc += f"[p0][p1]vstack{grade}[v]"
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, t_place):.3f}", "-i", str(place.path),
         "-ss", f"{max(0, t_host):.3f}", "-i", str(host.path), "-filter_complex", fc, "-map", "[v]", "-frames:v", str(n),
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)])


PULL_LEAD, PULL_TIME = 0.7, 0.9     # the picture opens up this long before the line's last word ends, over this long
PULL_WIDE = 1.25                    # how much of the wide picture it ends on: its width as a share of the source's height


def pull_view(u: float, win: dict, src_w: int, src_h: int, face_at: float) -> tuple[float, float, float]:
    """The view at one moment of a pull-back (u: 0 = the shot's own crop, 1 = the place): (left, top, width) in
    source pixels. The view is always 9:16, so once it's taller than the source there's black above and below."""
    u = min(1.0, max(0.0, u))
    u = u * u * (3 - 2 * u)
    w1 = max(float(win["w"]), min(float(src_w), src_h * PULL_WIDE))
    face = win["x"] + win["fx"] * win["w"]
    x1 = min(max(0.0, face - face_at * w1), src_w - w1)
    y1 = -max(0.0, w1 * H / W - src_h) * 0.4                    # a little above the middle: captions sit under it
    w = win["w"] * (w1 / win["w"]) ** u
    q = (w - win["w"]) / (w1 - win["w"]) if w1 > win["w"] else 0.0
    return win["x"] + (x1 - win["x"]) * q, win["y"] + (y1 - win["y"]) * q, w


def render_pull(vid: VideoInfo, src_t: float, n_frames: int, win: dict, starts: float, face_at: float, out: Path,
                grade: str) -> None:
    """One shot that opens up from the host to the whole place, `starts` seconds in: the reveal of "I built this"."""
    import cv2
    sw, sh, n = vid.width, vid.height, max(1, n_frames)
    read = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{max(0, src_t):.3f}", "-i", str(vid.path), "-vf",
                             f"{vid.look + ',' if vid.look else ''}fps={FPS}:start_time=0,scale={sw}:{sh}", "-frames:v", str(n),
                             "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    write = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                              "-r", str(FPS), "-i", "-", "-vf", f"setsar=1{grade}", "-c:v", "libx264", "-preset", "veryfast",
                              "-crf", "14", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)], stdin=subprocess.PIPE)
    rows, last = np.arange(H, dtype=np.float32), None
    for i in range(n):
        raw = read.stdout.read(sw * sh * 3)
        if len(raw) == sw * sh * 3:
            last = np.frombuffer(raw, np.uint8).reshape(sh, sw, 3)
        if last is None:
            break
        x, y, w = pull_view((i / FPS - starts) / PULL_TIME, win, sw, sh, face_at)
        s = W / w
        f = cv2.warpAffine(last, np.float32([[s, 0, -x * s], [0, s, -y * s]]), (W, H), flags=cv2.INTER_AREA)
        top, end = -y * s, (sh - y) * s
        if top > 0.5 or end < H - 0.5:                          # its edges melt into the black instead of ending in a line
            soft = min(110.0, 0.5 * max(top, H - end) + 1)
            f = (f * np.clip(np.minimum((rows - top) / soft, (end - rows) / soft), 0, 1)[:, None, None]).astype(np.uint8)
        write.stdin.write(f.tobytes())
    write.stdin.close()
    read.stdout.close()
    read.wait()
    if write.wait() or last is None:
        raise RuntimeError(f"the pull-back shot at {src_t:.1f} s couldn't be made")


GRADE = (",eq=contrast=1.05:saturation=1.04:gamma=0.99,"
         "colorbalance=rs=0.015:gs=0.005:bs=-0.02:rm=0.01:bm=-0.01,"
         "unsharp=5:5:0.35:5:5:0")

# The studio (basement, every light 3300K, cameras white-balanced to 3300K, black curtain, orange wash,
# the neon): footage arrives neutral and clean. Keep blacks deep but not crushed, a little contrast,
# skin slightly warm, orange left alone (the brand colour must stay #FF4F00-ish), a whisper of grain
# so the phone's smoothing doesn't read plastic.
STUDIO_GRADE = (",eq=contrast=1.05:saturation=1.05:gamma=1.0,"
                "colorbalance=rm=0.025:gm=0.008:bm=-0.03:rh=0.01:bh=-0.025,"      # warmth in the skin's tones only
                "curves=all='0/0 0.2/0.17 0.5/0.52 0.8/0.81 1/0.96',"               # deep blacks, white shirt held back
                "unsharp=5:5:0.25:5:5:0,noise=alls=3:allf=t")

# look -> (grade, calm the wall)
LOOKS = {"phone": (GRADE, True), "studio": (STUDIO_GRADE, False), "plain": (GRADE, False)}


# ---------------------------------------------------------------- captions

SHADE_FROM, SHADE_FULL = 470, 620       # rows: a white cap or wall above the first is never touched, shoulders are
SHADE_AIM, SHADE_BRIGHT, SHADE_MOST = 172, 180, 0.2


def caption_shade(video: Path, out: Path) -> Path | None:
    """White words over light clothes are hard to read however big they are, and a bright shirt pulls the eye off
    the face. When it's bright behind the captions, the pale cloth is dimmed evenly, folds and tint kept
    (shade_filter picks it out). Returns how much to dim each row, as a grey picture, or None when it isn't bright."""
    from PIL import Image
    top, bot = CAP_Y - 90, CAP_Y + 90
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf",
                          f"fps=1,crop={W * 2 // 3}:{bot - top}:{W // 6}:{top},scale=72:18,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    if not raw:
        return None
    level = float(np.median(np.frombuffer(raw, np.uint8)))
    if level < SHADE_BRIGHT:
        return None
    x = np.clip((np.arange(H) - SHADE_FROM) / (SHADE_FULL - SHADE_FROM), 0, 1)
    a = np.round(255 * min(SHADE_MOST, 1 - SHADE_AIM / level) * x * x * (3 - 2 * x)).astype(np.uint8)
    Image.fromarray(np.repeat(a[:, None], W, axis=1), "L").save(out)
    return out


def shade_filter(src: str, rows: str, out: str) -> str:
    """Dim what isn't skin. Skin, light or dark, has far less blue in it than red; white, grey and cream cloth have
    nearly as much. Told by that share and not by brightness, bright cloth and its folds dim alike and keep their shape."""
    share = "clip((A/max(B\\,1)-0.74)/0.12\\,0\\,1)"
    return (f"{src}split=3[sh0][sh1][sh2];[sh1]scale={W // 2}:{H // 2},format=gbrp,split[shc][shd];"
            "[shc]extractplanes=b[shu];[shd]extractplanes=r[shw];"      # one at a time: never in doubt which is which
            f"[shu][shw]blend=all_expr='255*{share}',gblur=sigma=2,scale={W}:{H}[shk];"
            f"{rows}format=gray[shr];[shk][shr]blend=all_mode=multiply:shortest=1[sha];"
            "[sh2]format=rgb24,lutrgb=r=0:g=0:b=0[shb];[shb][sha]alphamerge[she];"
            f"[sh0][she]overlay=shortest=1,format=yuv420p{out}")


def _ts(t: float) -> str:
    cs = int(round(max(0.0, t) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


STOP = set("""a an the and or but so to of in on at for with from by is am are was were be been being i
i'm im you we they he she it this that these those my your our me us them just like um uh oh yeah okay
there here what about all have has had do did does will would can could going gonna get got its it's
then than as if not no up out into because very really""".split())


WEAK = set("a an the to of and or but so very my your our is am are was i i'm it's that this for with in on at like just".split())


# a number belongs with what it counts ("two weeks"), an adjective like "full-time" with its noun
COUNTS = set("one two three four five six seven eight nine ten twelve twenty thirty forty fifty hundred thousand "
             "million first second third last next every each some many few".split())


def _holds_on(w: str) -> bool:
    """Would ending a caption page on this word split it from the word it belongs to?"""
    bare = re.sub(r"[^a-z0-9'-]", "", w.lower())
    return bare in WEAK or bare in COUNTS or bare.isdigit() or bare.endswith("-time")


def _clean(w: str) -> str:
    w = w.replace("{", "(").replace("}", ")").replace("\\", "/")
    return re.sub(r"[,;:]+$", "", w)


# widest one-line caption page: centred, it must stay clear of the apps' like/comment/share column on the
# right (SH-SAFE-ZONES, 162 px), so 1080 - 2 x 162 = 756. Wider pages go on two lines. (Was 880, which ran
# under the buttons on YouTube Shorts and TikTok.)
CAP_MAX_PX = 1080 - 2 * 162


@lru_cache(maxsize=4096)
def _cap_px(text: str) -> float:
    """Width of a caption line in pixels as libass draws it (the quality gate's own measure)."""
    try:
        from .quality import _styles, _text_width
        font, size, sp, pad, _ = _styles()["Cap"]
        return float(_text_width(text, font, size, sp) + 2 * pad)
    except Exception:
        return len(text) * 40.0


# SH-LINE-BREAKS (Netflix English timed-text guide): break after punctuation or before a conjunction or
# preposition; never leave an article, possessive or pronoun hanging at the end of the top line.
_HANG = set("a an the my your our his her their its this that these those i we you they he she it to "
            "not don't can't won't is are was were will would".split())
_BREAK_BEFORE = set("and but or so because if when while then to of in on at for with from about into like".split())


def _break_cost(ws: list[str], i: int) -> float:
    """Cost of breaking the words ws into ws[:i] / ws[i:]: width difference plus how badly it reads."""
    cost = abs(len(" ".join(ws[:i])) - len(" ".join(ws[i:])))
    prev = re.sub(r"[^a-z']", "", ws[i - 1].lower())
    nxt = re.sub(r"[^a-z']", "", ws[i].lower())
    if prev in _HANG:
        cost += 8
    cost += 30 * sum(_cap_px(" ".join(x)) > CAP_MAX_PX for x in (ws[:i], ws[i:]))
    if re.search(r"[,.;:!?]$", ws[i - 1]) or nxt in _BREAK_BEFORE:
        cost -= 4
    return cost


def _balance(ws: list[str]) -> int:
    """Where to break a page into two lines: about the same width, at a natural break in the phrase."""
    return min(range(1, len(ws)), key=lambda i: _break_cost(ws, i)) if len(ws) > 1 else 1


# words that lean on the next one: a page never ends on them while there's a choice
_DANGLES = WEAK | set("if he she we they you it who whose when where what how why which because while would could should "
                      "can will might must may can't won't don't didn't not wasn't isn't aren't weren't doesn't couldn't wouldn't shouldn't there's here's he's she's they're we're you're "
                      "i've we've i'd i'll we'll going gonna every some any no more less than really also even as "
                      "be been were have has had his their its these those".split())
_OBJECTS = set("me him us them myself himself herself themselves".split())      # belong to the verb before them


_CLAUSE = set("i i'm i've i'd i'll we we're we've you you're he he's she she's they they're it's there's".split())
_VERB = set("is was are were isn't wasn't aren't weren't".split())
_OF_PAIR = set("kind kinds sort type lot lots bit couple rest most part one some all none each out because".split())      # "kind of", never "kind / of"


STUMBLE = 1.0        # seconds: a shorter pause after a small word ("in ... the") is them finding the next one, not a break


def _bare(w: dict) -> str:
    return re.sub(r"[^a-z0-9'-]", "", w["w"].lower())


def _page_break(a: dict, b: dict, c: dict | None = None, before: dict | None = None) -> float:
    """How badly a caption reads when one page ends on a and the next starts on b (c: the word after b,
    before: the one before a)."""
    gap = b["s"] - a["e"]
    if re.search(r"[.?!,;:]$", a["w"]):
        return 0.0
    bare, nxt = (re.sub(r"[^a-z0-9'-]", "", x["w"].lower()) for x in (a, b))
    lean = 1.0 if gap < 0.28 else 0.85 if gap < STUMBLE else 0.2     # only a real pause excuses it
    cost = 1.2 - 4 * min(max(gap, 0.0), 0.25)
    # "here's the thing is / I'm tired": the "is" belongs to what's before it when a whole new sentence follows
    if bare in ("is", "was") and nxt in _CLAUSE:
        return min(cost, 0.4)
    if nxt in ("is", "was") and c is not None and re.sub(r"[^a-z']", "", c["w"].lower()) in _CLAUSE:
        return cost + 3.0 * lean
    if nxt in _VERB and before is not None and before["w"].lower() in ("of", "about", "in", "with"):
        return min(cost, 0.6)                    # "a lot of it / wasn't his fault": all of the subject, then what's said of it
    if nxt == "of" and bare in _OF_PAIR:
        return cost + 3.0 * lean
    if bare in ("do", "does", "did") and nxt in _CLAUSE:
        return cost + 3.0 * lean                 # "do you realize", never "do / you realize"
    if bare in ("here", "there") and nxt in _CLAUSE | {"is", "are", "was", "were"}:
        return cost + 3.0 * lean                 # "here we are", never "here / we are"
    if bare in _DANGLES or _holds_on(a["w"]):
        cost += 3.0 * lean
    elif nxt in _OBJECTS:
        cost += 3.0 * lean
    elif nxt in _BREAK_BEFORE:
        cost -= 0.5
    return cost


def phrases(words: list[dict], max_words: int = 4, max_chars: int = 19, min_page: float = 0.0,
            two_lines_from: float = 0.0) -> list[list[dict]]:
    """Caption pages that follow how they talk. Every way of cutting the words into pages is weighed at once
    (does it break where the phrase does, does it fit, is there time to read it), so one good break is never
    bought with a bad one next to it."""
    ws = [w for w in words if re.sub(r"[^a-z']", "", w["w"].lower()) not in FILLERS]
    if not ws:
        return []
    min_page = max(min_page, MIN_PAGE)

    def page(i: int, j: int) -> float | None:
        """Cost of showing words i..j-1 as one page; None when it can't be done."""
        p = ws[i:j]
        n, texts = len(p), [x["w"] for x in p]
        text = " ".join(texts)
        cost = 0.8                                                   # fewer page flips are calmer
        if n > 1:
            for a, b in zip(p, p[1:]):
                gap = b["s"] - a["e"]
                small = _bare(a) in _DANGLES or _holds_on(a["w"])     # "person in ... the universe": one phrase, said slowly
                if gap > (STUMBLE if small else 0.6):
                    return None                                      # the words after a pause wait for it
                cost += (1.5 if small else 5) * max(0.0, gap - 0.28)
                if re.search(r"[.?!]$", a["w"]):
                    cost += 5
                elif re.search(r"[,;:]$", a["w"]):
                    cost += 1.0
            if _cap_px(text) > CAP_MAX_PX or (len(text) > max_chars + 2 and n > max_words + 3):
                if p[0]["s"] < two_lines_from or n > 2 * max_words + 1:  # the headline is still up: one line only
                    return None
                k = _balance(texts)
                lines = [" ".join(texts[:k]), " ".join(texts[k:])]
                if max(map(_cap_px, lines)) > CAP_MAX_PX:            # letters differ in width: only the drawn width counts
                    return None
                cost += 0.9
            cost += 0.4 * max(0, n - max_words - 1)
        if i == 0 and n <= 2 and j < len(ws) and not re.search(r"[.?!,;:]$", texts[-1]):
            cost += 1.5                                              # the hook is a thought, not its first two words
        if n == 1 and not re.search(r"[.?!,;:]$", texts[0]):
            cost += 1.0                                              # one word alone reads choppy
        end = p[-1]["e"] + 0.45
        if j < len(ws):
            end = min(end, ws[j]["s"])
        d = end - p[0]["s"]
        need = max(min_page if n > 1 else min_page * 0.7, n / 6.0)
        if d < need:
            cost += 3 + 12 * (need - d)                              # gone before it's read
        return cost + 0.6 * max(0.0, d - 2.8)

    best: list[tuple[float, int]] = [(0.0, 0)] + [(1e9, 0)] * len(ws)
    for j in range(1, len(ws) + 1):
        for i in range(max(0, j - 2 * max_words - 1), j):
            c = page(i, j)
            if c is None:
                if j - i > 1:
                    continue
                c = 9.0
            c += best[i][0] + (_page_break(ws[j - 1], ws[j], ws[j + 1] if j + 1 < len(ws) else None,
                                            ws[j - 2] if j > 1 else None) if j < len(ws) else 0.0)
            if c < best[j][0]:
                best[j] = (c, i)
    out, j = [], len(ws)
    while j:
        out.append(ws[best[j][1]:j])
        j = best[j][1]
    return out[::-1]


def _key_index(page: list[dict], keywords: set[str]) -> int | None:
    best, score = None, 0.0
    for i, w in enumerate(page):
        bare = re.sub(r"[^a-z0-9$']", "", w["w"].lower())
        if not bare or (bare in STOP and bare not in keywords):
            continue
        s = 0.0
        if bare.strip("$") in keywords or bare in keywords:
            s = 10
        elif re.search(r"\d", bare):
            s = 8
        if s > score:
            best, score = i, s
    return best


def _two_lines(text: str, max_chars: int = 16) -> str:
    """A headline wider than the frame comes in two balanced lines."""
    text = text.replace(r"\N", " ")
    ws = text.split()
    if len(text) <= max_chars or len(ws) < 2:
        return text
    k = _balance(ws)
    return " ".join(ws[:k]) + r"\N" + " ".join(ws[k:])


def caption_ass(words: list[dict], length: float, keywords: list[str] | None = None,
                launch: bool = False, last_word_end: float | None = None, hook: str | None = None,
                hook_len: float = 2.6, max_chars: int = 19, hook_y: int = HOOK_Y, min_page: float = 0.0,
                cuts: list[float] = (), held: list[tuple[float, float]] = ()) -> str:
    cream, black, red = ass_color(CREAM), ass_color(BLACK), ass_color(RED)
    shadow = "&H64000000"
    kw = {k.lower().strip("$") for k in (keywords or [])}
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter,90,&H00FFFFFF,&H00FFFFFF,&H00141414,&H80000000,-1,0,0,0,100,100,0,0,1,6,1.5,5,80,80,0,1
Style: Hook,{DISPLAY_FONT},118,{black},{black},{cream},{cream},0,0,0,0,100,100,1,0,3,22,0,5,70,70,0,1
Style: Tag,Inter,40,{black},{black},{cream},{cream},-1,0,0,0,100,100,1.5,0,3,16,0,5,60,60,0,1
Style: TagName,{DISPLAY_FONT},84,{cream},{cream},{black},{black},0,0,0,0,100,100,1.5,0,3,16,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [head]
    first_end = next((w["e"] for w in words if re.search(r"[.?!]$", w["w"])), hook_len)
    hook_end = min(length, max(2.4, min(4.0, first_end + 0.2))) if hook_len == 2.6 else min(hook_len, length)
    pg = phrases(words, max_chars=max_chars, min_page=min_page, two_lines_from=hook_end + 0.1 if hook else 0.0)
    tag_at = min(length - 0.9, (last_word_end or length) + 0.05) if launch and length > 6 else length
    for k, page in enumerate(pg):
        s = max(0.0, page[0]["s"] - 0.05)
        if s < FIRST_CAPTION and not lines[1:]:
            s = 0.0                                     # nobody scrolls past an empty first frame waiting for words
        nxt = pg[k + 1][0]["s"] - 0.05 if k + 1 < len(pg) else length
        e = min(length, nxt, page[-1]["e"] + 0.45, tag_at)
        # words already said go with their picture: held over a cut, they sit on a shot they don't belong to
        e = min([e] + [c for c in cuts if c >= page[-1]["e"] - 0.02 and c - s >= MIN_PAGE])
        # a pause in the middle of a held line: the half-said line stays up, waiting with them
        if not _sentence_end(page[-1]["w"]) and any(a - 0.1 <= page[-1]["s"] <= b for a, b in held):
            e = max(e, min(length, nxt))
            wait = e - page[-1]["e"]
        else:
            wait = 0.0
        if e - s < 0.12:
            e = min(length, s + 0.12)
        ki = _key_index(page, kw)
        txt = []
        for i, w in enumerate(page):
            t = _clean(w["w"])
            if i == ki:
                t = r"{\c" + red + "&}" + t + r"{\c&HFFFFFF&}"
            txt.append(t)
        text = " ".join(w["w"] for w in page)
        if len(page) > 1 and (_cap_px(text) > CAP_MAX_PX
                              or (len(text) > max_chars + 2 and _cap_px(text) > CAP_MAX_PX - 60)):
            k = _balance([w["w"] for w in page])
            txt = txt[:k - 1] + [txt[k - 1] + r"\N" + txt[k]] + txt[k + 1:]
        if wait >= HELD_SILENCE:
            # frozen words read as a forgotten line: dots arriving one by one say the pause is on purpose.
            # They hold their place from the start, so the words never shift.
            t0 = (page[-1]["e"] - (s if s > 0.1 else 0)) * 1000
            for n in range(3):
                at = int(max(0, t0) + 80 + n * min(400, wait * 250))
                txt[-1] += r"{\alpha&HFF&\t(%d,%d,\alpha&H00&)}." % (at, at + 60)
        fade = r"\fad(70,0)" if s > 0.1 else ""      # the first words are there on the very first frame
        lines.append(f"Dialogue: 0,{_ts(s if s > 0.1 else 0)},{_ts(e)},Cap,,0,0,0,,{{\\pos({W // 2},{CAP_Y}){fade}}}" + " ".join(txt))
    if hook:
        # the hook, as a sturdy headline on his chest for the first seconds (sound-off viewers decide here).
        # It stays until his first sentence lands (2.4-4 s), so a muted viewer can read it twice.
        hook_txt = r"\N".join(_clean(x).upper() for x in _two_lines(hook).split(r"\N"))
        # never lower than the captions' top: the quality gate's "hook lower" fix pushed the box over
        # his first words (seen on 3 of 5 test episodes, 2026-12-18). Half the box: ~74 px a line + border.
        half = 30 + 74 * (hook_txt.count(r"\N") + 1)
        hy = min(hook_y - (62 if chr(92) in hook_txt else 0), CAP_Y - 72 - half)
        lines.append(f"Dialogue: 3,{_ts(0)},{_ts(hook_end)},Hook,,0,0,0,,"
                     f"{{\\an5\\pos({W // 2},{hy})\\fad(0,160)}}{hook_txt}")
    if launch and length > 6:
        a = min(length - 0.9, (last_word_end or length) + 0.05)
        lines.append(f"Dialogue: 2,{_ts(a)},{_ts(length)},TagName,,0,0,0,,"
                     f"{{\\an5\\pos({W // 2},{CAP_Y - 20})\\fad(180,0)}}{SHOW_NAME}")
        lines.append(f"Dialogue: 2,{_ts(a + 0.12)},{_ts(length)},Tag,,0,0,0,,"
                     f"{{\\an5\\pos({W // 2},{CAP_Y + 78})\\fad(180,0)}}{LAUNCH_KICKER}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- sound

# Voice chains. "phone": the iPhone's own mic across a room (rumble, hiss, boxy mids, harsh "s").
# "mv7": the Shure MV7+ dynamic mic a few inches away in the basement studio: already clean and close,
# so only light noise reduction (the furnace is handled by hum notches found in the room tone),
# a touch of warmth and presence, a firmer leveller for a podcast voice.
VOICE_CHAINS = {
    "phone": ("highpass=f=80,lowpass=f=15500,"
              "afftdn=nr=8:nf=-42:tn=1,"
              "equalizer=f=220:t=q:w=1.2:g=-1.5,equalizer=f=3200:t=q:w=1.4:g=1.5,"
              "acompressor=threshold=-21dB:ratio=2.6:attack=12:release=140:makeup=1.5"),
    "mv7": ("highpass=f=70,lowpass=f=16000,"
            "afftdn=nr=5:nf=-50:tn=1,"
            "equalizer=f=140:t=q:w=1.0:g=1.0,equalizer=f=350:t=q:w=1.4:g=-2.5,equalizer=f=2600:t=q:w=0.9:g=2.5,"
            "acompressor=threshold=-20dB:ratio=3:attack=8:release=120:makeup=1.5"),
}
LOUD = "loudnorm=I=-14:TP=-1.5:LRA=8"
VOICE_CHAIN = VOICE_CHAINS["phone"] + "," + LOUD


def hum_notches(audio: Path, t0: float, t1: float, room_tone: tuple[float, float] | None = None) -> str:
    """Steady hum (a furnace, a fridge, mains buzz) shows up as narrow peaks in the quietest moments.
    Find them (40-1000 Hz) in the room tone, or else in the quietest second of this range, and notch them.
    Returns ffmpeg filters ('' when the room is clean)."""
    import subprocess
    a, b = room_tone or (t0, t1)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, a):.3f}", "-t", f"{max(0.5, b - a):.3f}",
                        "-i", str(audio), "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True)
    x = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768
    sr = 16000
    if len(x) < sr // 2:
        return ""
    if not room_tone:       # the quietest second (between his words)
        hop = sr // 4
        rms = [float(np.sqrt(np.mean(x[i:i + sr] ** 2) + 1e-12)) for i in range(0, max(1, len(x) - sr), hop)]
        i = int(np.argmin(rms)) * hop
        x = x[i:i + sr]
    n = 1 << int(np.ceil(np.log2(len(x))))
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)), n))
    f = np.fft.rfftfreq(n, 1 / sr)
    db = 20 * np.log10(spec + 1e-9)
    out = []
    band = (f > 40) & (f < 1000)
    idx = np.where(band)[0]
    for k in idx[3:-3]:
        lo, hi = max(0, k - int(25 / (f[1]))), k + int(25 / f[1])
        floor = np.median(db[lo:hi])
        if db[k] == db[k - 3:k + 4].max() and db[k] - floor > 14:
            if not out or f[k] - out[-1] > 12:
                out.append(float(f[k]))
    out = out[:6]
    return ",".join(f"bandreject=f={hz:.1f}:width_type=q:w=30" for hz in out)


def _integrated(path: Path, upto: float | None = None) -> float | None:
    import subprocess
    r = subprocess.run(["ffmpeg", "-nostats", *(["-t", f"{upto:.3f}"] if upto else []), "-i", str(path),
                        "-map", "0:a", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else None


def _hit_loudness(final: Path, cdir: Path, target: float = -14.0) -> None:
    """One-pass loudnorm lands 1-2 dB low on short speech; nudge to -14 LUFS under a -1 dB ceiling."""
    i = _integrated(final)
    if i is None or abs(i - target) < 0.4:
        return
    tmp = cdir / "loud.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(final), "-c:v", "copy",
         "-af", f"volume={target - i:.2f}dB,alimiter=limit=0.89:attack=3:release=60:level=0,aresample=48000",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)])
    tmp.replace(final)


def stillest_moment(video: Path, t0: float, t1: float) -> float:
    """The calmest frame in [t0, t1] (least movement next to it): no blur from a moving hand or a word
    half-said. A cover is the first thing a scroller sees (MrBeast's whole point), so it must be clean."""
    import subprocess
    t0, t1 = max(0.0, t0), max(t0 + 0.2, t1)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.2f}", "-t", f"{t1 - t0:.2f}", "-i", str(video),
                        "-vf", "fps=10,scale=90:160,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    fr = np.frombuffer(r.stdout, np.uint8)
    n = len(fr) // (90 * 160)
    if n < 3:
        return t0
    fr = fr[:n * 90 * 160].reshape(n, 160, 90).astype(np.float32)
    mv = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    score = [mv[max(0, i - 1)] + mv[min(len(mv) - 1, i)] for i in range(n)]
    return t0 + int(np.argmin(score)) / 10


def cover_moment(video: Path, length: float, fallback: float, step: float = 0.4) -> float:
    """The best face anywhere in the clip for its cover: turned to us, sharp, not mid-word. The end of a clip is
    often a turned head or a reach for the desk, so the last second is only the fallback (no face found)."""
    import subprocess
    try:
        from PIL import Image
        from .thumbnail import score_frame
        w, h = 540, 960
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-t", f"{max(0.5, length - 0.1):.2f}", "-vf",
                              f"fps={1 / step:.3f},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True).stdout
        fr = np.frombuffer(raw[:len(raw) // (w * h * 3) * w * h * 3], np.uint8).reshape(-1, h, w, 3)
        best = (0.0, None)
        for i, f in enumerate(fr):
            d: dict = {}
            sc, box = score_frame(Image.fromarray(f), d)
            if box and d["facing"] > 0.45:
                sc *= 0.4 + 0.6 * d["facing"]
                if sc > best[0]:
                    best = (sc, i * step)
        if best[1] is None:
            return fallback
        # the calmest frame right around it, so a blink or a blur a tenth of a second away isn't the one kept
        return stillest_moment(video, best[1] - 0.1, best[1] + 0.2)
    except Exception:
        return fallback


def make_cover(video: Path, t: float, words: str, out: Path, cdir: Path) -> None:
    """Cover picture for the post (Reels/TikTok grid, Shorts picker): a clean frame of him from the
    end beat (usually a real smile), the hook in the show's poster type, and the badge."""
    cream, black = ass_color(CREAM), ass_color(BLACK)
    ass = cdir / "cover.ass"
    text = _clean(words).upper()
    # two balanced lines
    ws = text.split()
    if len(ws) > 3:
        k = min(range(1, len(ws)), key=lambda i: abs(len(" ".join(ws[:i])) - len(" ".join(ws[i:]))))
        text = " ".join(ws[:k]) + r"\N" + " ".join(ws[k:])
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cover,{DISPLAY_FONT},128,{black},{black},{cream},{cream},0,0,0,0,100,100,1,0,3,26,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:05.00,Cover,,0,0,0,,{{\\an5\\pos({W // 2},{HOOK_Y + 60})}}{text}
""")
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, t):.2f}", "-i", str(video), "-loop", "1", "-i", str(BADGE),
         "-filter_complex",
         f"[0:v]ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[g];"
         f"[1:v]scale={BADGE_SIZE}:{BADGE_SIZE}:flags=lanczos,format=rgba[pba];"
         f"[g][pba]overlay=x={BADGE_X}:y={BADGE_Y}",
         "-frames:v", "1", "-q:v", "2", str(out)])


# ---------------------------------------------------------------- the clip

def _ass_path(p: Path) -> str:
    from .render import _ass_path as same     # one escaper: render's handles a ' in the folder name
    return same(p)


def split_for_angles(shots: list[dict], words: list[dict], min_len: float = 2.6) -> list[dict]:
    """With two cameras, a long kept piece is split where a thought ends (a finished sentence),
    so the edit can change angle on a new thought, never mid-sentence."""
    out = []
    for sh in shots:
        ends = [w["e"] + 0.06 for w in words if sh["s"] + min_len < w["e"] < sh["e"] - min_len
                and re.search(r"[.?!]$", w["w"])]
        cuts, last = [], sh["s"]
        for t in ends:
            if t - last >= min_len:
                cuts.append(t)
                last = t
        pts = [sh["s"], *cuts, sh["e"]]
        out += [{**sh, "s": a, "e": b} for a, b in zip(pts, pts[1:])]
    return out


def choose_angles(shots: list[dict], two_cam: bool, mood: str = "") -> list[int]:
    """Camera A (eye level, he talks to you) is home. Camera B (30-45 degrees) comes in for a new thought
    after he has held A for a while, and never for the opening line, an emphasis line or the last line:
    those are said to the viewer, so they belong on the lens he is looking into. B never runs long.
    A tender clip is told to one person: B is one or two short looks (a fifth of it at most), and never in the
    last third, where the point lands."""
    if not two_cam:
        return [0] * len(shots)
    tender = mood == "tender"
    hold_a = 7.0 if tender else 3.0
    whole = sum(x["e"] - x["s"] for x in shots)
    out, on_a, on_b, all_b, at = [], 0.0, 0.0, 0.0, 0.0
    for i, sh in enumerate(shots):
        d = sh["e"] - sh["s"]
        at += d
        first, last = i == 0, i == len(shots) - 1
        cur = out[-1] if out else 0
        if sh.get("room"):                        # the place itself is the point: even first or last
            pick = 1
        elif first or last or sh["emph"] or (sh.get("lens") and not sh.get("side")):
            pick = 0
        elif sh.get("side"):                      # the plan asked for it
            pick = 1
        elif tender and (all_b + d > 0.2 * whole or at > 0.67 * whole):
            pick = 0
        elif cur == 0 and on_a >= hold_a and d >= 2.0 and at - d >= min(FIRST_LOOK, 0.3 * whole):
            pick = 1
        elif cur == 1 and (on_b >= 4.5 or d > 7.0):
            pick = 0
        else:
            pick = cur
        if pick == 0:
            on_a, on_b = (on_a + d if cur == 0 else d), 0.0
        else:
            on_b, on_a = (on_b + d if cur == 1 else d), 0.0
            all_b += d
        out.append(pick)
    return out


FIRST_LOOK = 5.0   # seconds a short stays on the lens before any other angle (0.3 of a very short one): a stranger is still deciding
OPEN_LIFT = 5.0    # dB the music's quiet opening is raised, easing to 0 as it builds
MUSIC_GAP = 12.0   # dB the music sits under the voice while they talk ("2/3 the video, 1/3 music")
END_BEAT = 0.8     # seconds kept after the last word, so it lands instead of being cut off


def end_beat(segs: list[tuple[float, float]], words: list[dict], sources, beat: float = END_BEAT
             ) -> tuple[list[tuple[float, float]], float | None]:
    """Let the last word land: the last piece runs at least `beat` past the last word. If they go straight
    on into the next sentence, the picture keeps running on them but that sound is faded out (and never
    captioned): the music carries the beat, the way editors end on a reaction. Returns (segs, mute_at)."""
    if not segs or beat <= 0:
        return segs, None
    s0, e0 = segs[-1]
    said = [w for w in words if s0 <= (w["s"] + w["e"]) / 2 <= e0]
    if not said:
        return segs, None
    le = max(w["e"] for w in said)
    cover = max((off + v.duration for v, off in sources if off - 0.01 <= s0), default=e0)
    want = min(le + beat, cover - 0.02)
    if e0 >= want:
        return segs, None
    nxt = [w["s"] for w in words if w["s"] >= le - 0.02 and not any(w is x for x in said)]
    mute = max(le + 0.05, min(nxt) - 0.03) if nxt and min(nxt) < want else None
    return segs[:-1] + [(s0, want)], mute


SETTLE = 3.2       # the longest an ending waits for the speaker to face the lens again


def _face_values(vid: VideoInfo, t0: float, t1: float, fps: float, value, width: int = 960) -> list[tuple[float, float | None]]:
    """value(frame, face) at each moment of a stretch; None where no face is seen."""
    import subprocess
    try:
        import cv2
        from .reframe import YUNET
        if not YUNET.exists():
            return []
        w, h = width, int(width * vid.height / vid.width) // 2 * 2
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t0):.3f}", "-t", f"{t1 - t0:.3f}", "-i",
                              str(vid.path), "-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "bgr24",
                              "-"], capture_output=True).stdout
        fr = np.frombuffer(raw[:len(raw) // (w * h * 3) * w * h * 3], np.uint8).reshape(-1, h, w, 3)
        det = cv2.FaceDetectorYN.create(str(YUNET), "", (w, h), 0.6)
    except Exception:
        return []
    out = []
    for i, f in enumerate(fr):
        _, found = det.detect(np.ascontiguousarray(f))
        y = None
        if found is not None and len(found):
            b = max(found, key=lambda r: r[2] * r[3] * r[-1])
            y = value(f, b)
        out.append((t0 + i / fps, y))
    return out


def lens_yaw(vid: VideoInfo, t0: float, t1: float, fps: float = 6.0) -> list[tuple[float, float | None]]:
    """How far the speaker is turned from this camera at each moment (0 = facing it; None = no face seen)."""
    return _face_values(vid, t0, t1, fps,
                        lambda f, b: float((b[8] - (b[4] + b[6]) / 2) / max(1.0, abs(b[6] - b[4]))))


FACING, FACING_LEAST = 0.22, 1.5    # a face turned less than this is looking into the lens; for at least this many seconds


def facing_stretches(b: list[tuple[float, float | None]], a: list[tuple[float, float | None]],
                     gap: float = 0.6) -> list[tuple[float, float]]:
    """The stretches where the host talks into camera B: turned to its lens for a while, and clearly away from
    camera A's. b, a: (time, turn) samples of each camera on the same clock."""
    out: list[list[float]] = []
    for t, y in b:
        if y is None or abs(y) > FACING:
            continue
        if out and t - out[-1][1] <= gap:
            out[-1][1] = t
        else:
            out.append([t, t])
    keep = []
    for s, e in out:
        ya = [abs(y) for t, y in a if s <= t <= e and y is not None]
        yb = [abs(y) for t, y in b if s <= t <= e and y is not None]
        if e - s >= FACING_LEAST and (not ya or float(np.median(ya)) > float(np.median(yb)) + 0.1):
            keep.append((s, e))
    return keep


def talks_to_b(a: VideoInfo, a_off: float, b: VideoInfo, b_off: float, spans: list[tuple[float, float]],
               keep: Path | None = None, fps: float = 4.0) -> list[tuple[float, float]]:
    """facing_stretches() over parts of the recording (its clock; each camera starts at its offset). keep: a folder to
    save the answer in, so the next edit doesn't measure again."""
    out = []
    for s, e in clusters(spans, 2.0):
        f = Path(keep) / f"facing-{file_key(a.path)}-{file_key(b.path)}-{b_off:.2f}-{s:.1f}-{e:.1f}.json" if keep else None
        if f and f.exists():
            out += [tuple(x) for x in json.loads(f.read_text())]
            continue
        yb = [(t + b_off, y) for t, y in lens_yaw(b, max(0.0, s - b_off), min(b.duration, e - b_off), fps)]
        got = facing_stretches(yb, [])                       # camera A is only read where it could matter
        got = [x for s1, e1 in got for x in facing_stretches(
            [p for p in yb if s1 <= p[0] <= e1],
            [(t + a_off, y) for t, y in lens_yaw(a, max(0.0, s1 - a_off), min(a.duration, e1 - a_off), fps)])]
        if f:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(got))
        out += got
    return out


def eyes_open(vid: VideoInfo, t0: float, t1: float, fps: float = 15.0) -> list[tuple[float, float | None]]:
    """How open the speaker's eyes are at each moment (0 shut, 1 open)."""
    import cv2
    from .thumbnail import _eyes_open
    return _face_values(vid, t0, t1, fps, lambda f, b: _eyes_open(cv2.cvtColor(np.ascontiguousarray(f), cv2.COLOR_BGR2GRAY),
                                                                  b[4:14].reshape(5, 2), b[2]), width=1600)      # an eye is a few pixels in a small picture


def settle_end(end: float, last_word: float, next_word: float | None, yaws: list[tuple[float, float | None]],
               beat: float = END_BEAT) -> float:
    """End on the speaker facing the lens. If they've turned away on the closing beat, wait (up to SETTLE s
    after the last word, never into their next words) until they've been facing the lens for half a second;
    if they never do, keep the ending as it was."""
    ok = [(t, y is not None and abs(y) < 0.25) for t, y in yaws]
    near = [g for t, g in ok if end - 0.4 <= t <= end + 0.05]
    if not near or all(near):
        return end
    top = min(last_word + SETTLE, (next_word - 0.1) if next_word else 1e9)
    for i, (t, _) in enumerate(ok):
        run_ = [g for u, g in ok if t - 0.55 <= u <= t]
        if end < t <= top and len(run_) >= 3 and all(run_):
            return min(top, t + 0.25)
    return end


def gaps_in(voice_wav: Path, end_at: float, least: float = 0.45) -> list[tuple[float, float]]:
    """(start, seconds) of every pause in the voice up to end_at, measured from its sound."""
    import subprocess
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(voice_wav), "-ac", "1", "-ar", "8000", "-f",
                                      "f32le", "-"], capture_output=True).stdout, np.float32)
    k = 160                                              # 20 ms
    n = len(x) // k
    if n < 10:
        return []
    r = 20 * np.log10(np.sqrt((x[:n * k].reshape(n, k) ** 2).mean(1)) + 1e-9)
    quiet = r < np.percentile(r, 90) - 24
    out, i = [], 0
    while i < n:
        j = i
        while j < n and quiet[j]:
            j += 1
        if j > i and (j - i) * 0.02 >= least and i and j * 0.02 <= end_at + 0.1:
            out.append((round(i * 0.02, 2), round((j - i) * 0.02, 2)))
        i = max(j, i + 1)
    return out


def held_silence(words: list[dict], held: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The long pauses inside held lines: the music stops for them too, and comes back on the word that breaks them
    (a pause with music under it is only a gap; one with none is the joke, or the weight)."""
    return [(a["e"] + 0.1, b["s"] - 0.05) for a, b in zip(words, words[1:]) if b["s"] - a["e"] >= HELD_SILENCE
            and not _sentence_end(a["w"])                    # mid-sentence, whatever edges the transcript gave the line
            and any(x - 0.1 <= a["s"] <= y for x, y in held)]


def within(a: float, b: float, covered: list[tuple[float, float]]) -> tuple[float, float]:
    """A stretch, kept inside the recording it plays from: the breath added before a first word can reach back past the
    start of the recording, and the one after a last word past its end."""
    x, y = max(covered, key=lambda c: min(b, c[1]) - max(a, c[0]))
    return (max(a, x), min(b, y)) if min(b, y) > max(a, x) else (a, b)


def close_sentences(kept: list[dict], words: list[dict]) -> list[dict]:
    """Where part of a sentence was left out, the captions still read as sentences: "teach me [and tell me what...]
    How should I" becomes "teach me." and "How should I", never one run-on line. kept: words with "n", their place
    in `words`."""
    out = [dict(w) for w in kept]
    for a, b in zip(out, out[1:]):
        if b["n"] == a["n"] + 1:
            continue                                                  # nothing was left out between them
        ends = a["w"].rstrip("\"')")[-1:] in ".?!"
        starts = b["n"] == 0 or words[b["n"] - 1]["w"].rstrip("\"')")[-1:] in ".?!"
        clause = a["w"][-1:] in ",;" and b["w"][:1].isupper()        # "My son gets married, [and ... just,] I wasn't sure"
        if (starts or clause) and not ends:
            a["w"] = a["w"].rstrip(",;:-\u2013\u2014") + "."
        elif ends and not starts and b["w"][:1].islower():
            b["w"] = b["w"][:1].upper() + b["w"][1:]
    return out


def on_clip(a0: float, b0: float, remap: list[tuple[float, float, float]]) -> tuple[float, float] | None:
    """Where a stretch of the recording is heard on the short's own clock: remap = (start, end, place) per piece.
    By overlap, because the pieces are trimmed to the voice and rarely start or end exactly where a line does."""
    hit = [(max(a, a0) - a + p0, min(b, b0) - a + p0) for a, b, p0 in remap if min(b, b0) - max(a, a0) > 0.05]
    return (min(x for x, _ in hit), max(y for _, y in hit)) if hit else None


def tempo_spans(tempo, sents: dict, words: list[dict], remap: list[tuple[float, float, float]],
                length: float) -> list[tuple[float, float, float]]:
    """Plan "tempo": [[sentence, factor], ...] as (start, end, factor) on the short's own clock, from halfway through
    the pause before the line to halfway through the one after it."""
    out = []
    for i, f in tempo or []:
        at = on_clip(sents[i]["s"], sents[i]["e"], remap) if i in sents else None
        mine = [w for w in words if at and at[0] - 0.05 <= (w["s"] + w["e"]) / 2 <= at[1] + 0.05]
        if not mine or abs(float(f) - 1) < 0.02:
            continue
        a, b = mine[0]["s"], mine[-1]["e"]
        before = max((w["e"] for w in words if w["e"] <= a + 0.01 and w is not mine[0]), default=0.0)
        after = min((w["s"] for w in words if w["s"] >= b - 0.01 and w is not mine[-1]), default=min(length, b + 0.2))
        out.append((round((before + a) / 2 * FPS) / FPS, round((b + after) / 2 * FPS) / FPS, max(0.5, min(2.0, float(f)))))
    return sorted(out)


def tempo_time(t: float, spans: list[tuple[float, float, float]]) -> float:
    """Where a moment lands once the spans play slower or faster."""
    moved = 0.0
    for a, b, f in spans:
        moved += (min(max(t, a), b) - a) * (1 / f - 1)
    return t + moved


def retime(src: Path, dst: Path, spans: list[tuple[float, float, float]], length: float, video: bool) -> Path:
    """The picture (or the voice, at its own pitch) with those spans slower or faster. The filter that changes the pace
    comes out up to 40 ms long or short, so each piece is cut to its exact length: what follows stays on the lips."""
    edges, at = [], 0.0
    for a, b, f in spans:
        edges += [(at, a, 1.0), (a, b, f)]
        at = b
    edges = [(a, b, f) for a, b, f in [*edges, (at, length, 1.0)] if b - a > 1 / FPS / 2]
    n = len(edges)
    if video:
        fc = f"[0:v]split={n}" + "".join(f"[i{k}]" for k in range(n)) + ";" + ";".join(
            f"[i{k}]trim={a:.4f}:{b:.4f},setpts=(PTS-STARTPTS)/{f:.4f}[o{k}]" for k, (a, b, f) in enumerate(edges))
        fc += ";" + "".join(f"[o{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0[x]"
        enc = ["-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p"]
    else:
        fc = f"[0:a]asplit={n}" + "".join(f"[i{k}]" for k in range(n)) + ";" + ";".join(
            f"[i{k}]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS" + (f",atempo={f:.4f},apad=whole_dur={(b - a) / f:.4f},atrim=0:{(b - a) / f:.4f}" if f != 1 else "") + f"[o{k}]"
            for k, (a, b, f) in enumerate(edges))
        fc += ";" + "".join(f"[o{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[x]"
        enc = ["-c:a", "pcm_s16le"]
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-filter_complex", fc, "-map", "[x]", *enc, str(dst)])
    return dst


def music_bed(length: float, voice_wav: Path, cdir: Path, peak_at: float, end_at: float, mood: str = "lift",
              db: float = 0.0, launch: bool = False, hush: list[tuple[float, float]] | None = None) -> dict | None:
    """The show's own music under a short (composed here note by note, so it's safe on YouTube). It
    follows the story: sparse under the first lines, building to the best line, landing on the home chord
    with the last word and lifting after it. It ducks under the words and breathes back up in the pauses,
    so it moves with what is said, and it's set MUSIC_GAP dB under the voice (measured, not guessed):
    there to be felt, never over the words. db: the plan's nudge (+ louder, - quieter). hush: when the music is silent (short's clock)."""
    try:
        from . import coldopen as co
        import wave
        x = co.render_score(co.story_score(length + 0.5, peak_at, end_at, mood, gaps_in(voice_wav, end_at)), cdir, "short_music", length + 0.5)
    except Exception as e:   # no synth: the short still gets made, just without music
        print(f"    (music skipped: {e})")
        return None
    if hush:
        t = np.arange(len(x)) / co.SR
        still = np.ones(len(x), np.float32)
        for a, b in hush:
            still[(t >= a) & (t < b)] = 0
        still = co.movavg(still, int(0.3 * co.SR))
        x = x * (still[:, None] if x.ndim == 2 else still)
    raw = cdir / "music-raw.wav"
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(pcm.shape[1] if pcm.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(co.SR)
        w.writeframes(pcm.tobytes())
    lift, up = end_at + 0.05, (1.6 if launch else 1.0)
    out = cdir / "music.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-i", str(voice_wav), "-filter_complex",
         "[0:a]aresample=48000,aformat=channel_layouts=stereo[m];[1:a]aformat=channel_layouts=stereo[k];"
         "[m][k]sidechaincompress=threshold=0.1:ratio=2:attack=40:release=600:makeup=1[d];"
         # felt from the first line: the sparse opening is lifted, and the lift eases away as the music builds
         f"[d]volume='pow(10,{OPEN_LIFT / 20:.4f}*max(0,1-t/{max(1.0, 0.7 * peak_at):.2f}))"
         f"*if(gte(t,{lift:.2f}),1+{up}*min(1,(t-{lift:.2f})/0.6),1)':eval=frame,afade=t=in:d=0.4[o]",
         "-map", "[o]", "-t", f"{length:.3f}", str(out)])
    gap = MUSIC_GAP - db
    v, m = _integrated(voice_wav, end_at), _integrated(out, end_at)
    gain = (v - gap - m) if v is not None and m is not None and m > -70 else -12.0
    return {"file": out, "gain_db": round(gain, 2), "gap_db": gap, "mood": mood}


def eye_lead(first: float, yaws: list[tuple[float, float]], most: float = 0.5) -> float:
    """How much earlier the picture may start so a short opens on the speaker's eyes. 0 unless they turn away on
    the first line and were facing the lens just before it. yaws: (time, turn of the head, 0 = at the lens)."""
    yaws = [(t, y) for t, y in yaws if y is not None]
    away = [t for t, y in yaws if first <= t <= first + 1.0 and abs(y) > 0.33]
    if len(away) < 2:
        return 0.0
    before = sorted(((t, abs(y)) for t, y in yaws if first - most <= t < first), reverse=True)
    facing = [t for t, y in before if y < 0.25]
    if not facing or first - max(facing) > 0.3:             # already turning well before the line: no use
        return 0.0
    lead = 0.0
    for t, y in before:                                     # back through the time they were still facing the lens
        if t > max(facing):
            continue
        if y >= 0.25:
            break
        lead = first - t
    return round(lead, 2) if lead >= 0.2 else 0.0


def blink_lead(first: float, eyes: list[tuple[float, float | None]], most: float = 0.35) -> float:
    """How much earlier the picture may start when the first word lands on a blink: the first frame is what a
    scroller judges, and it's also the cover until they press play. 0 when the eyes are open, or shut before it too."""
    eyes = [(t, v) for t, v in eyes if v is not None]
    if not any(first - 0.04 <= t <= first + 0.2 and v < 0.3 for t, v in eyes):
        return 0.0
    lead = 0.0
    for t, v in sorted(((t, v) for t, v in eyes if first - most <= t < first), reverse=True):
        if v >= 0.45:
            lead = first - t
        elif lead or first - t > 0.15:                       # shut again further back, or shut all along
            break
    return round(lead, 2) if lead >= 0.12 else 0.0


def render_short(n: int, clip: dict, sources: list[tuple[VideoInfo, float]], audio: Path, audio_offset: float,
                 words: list[dict], work: Path, out_dir: Path, name: str, log=print,
                 sentences: list[dict] | None = None, angle_b: list[tuple[VideoInfo, float]] | None = None,
                 voice: str | None = None, look: str | None = None,
                 room_tone: tuple[float, float] | None = None) -> dict:
    """One finished vertical short in the human style.

    Everything is on the recording's clock. `sources` lists the video files with the recording
    time each one starts at (one file starting at 0 for a whole take, or several cut-out ranges).
    clip: start/end, or "pieces": [[start, end], ...] to join lines from different moments.
    Audio time = recording time + audio_offset."""
    sents = {x["id"]: x for x in sentences or []}
    pieces = clip.get("pieces") or [[clip["start"], clip["end"]]]
    try:
        words = snug_words(words, audio, audio_offset, min(a for a, _ in pieces) - 0.5, max(b for _, b in pieces) + 0.5)
    except Exception as e:                       # the transcript's own times still work
        log(f"    (word edges as transcribed: {e})")
    held = [(words[x["w0"]]["s"], words[x["w1"]]["e"]) if "w1" in x and x["w1"] < len(words) else (x["s"], x["e"])
            for x in (sents[i] for i in clip.get("hold") or [] if i in sents)]
    segs = []
    for k, (a, b) in enumerate(pieces):
        hold = clip.get("end_hold", 1.0) if k == len(pieces) - 1 else 0.0
        gap = float(clip.get("max_gap") or MAX_GAP)
        got = segments(words, a, b, clip.get("drop_sentences"), sentences, max_gap=gap, end_hold=hold,
                       held=held)
        if len(got) > 1:
            cap = float(clip.get("pause_max") or PAUSE_MAX.get(clip.get("mood") or "lift", 0.55))
            try:
                pics = pose_frames(sources, got[0][0], got[-1][1])
            except Exception as e:            # the pictures only make the cuts smoother: never a reason to stop
                log(f"    (cuts placed by sound only: {e})")
                pics = None
            got = breathe(got, words, cap, pics, gap)
        segs += got
    set_end = clip.get("end_hold")               # the plan chose how long the ending holds: no longer than that
    segs, mute_at = end_beat(segs, words, sources, float(clip.get("end_beat") or set_end or END_BEAT))
    if segs and mute_at is None and not set_end:
        s9, e9 = segs[-1]
        said = [w["e"] for w in words if s9 <= (w["s"] + w["e"]) / 2 <= e9]
        for v, off in sources:
            if said and off - 0.01 <= s9 and e9 <= off + v.duration:
                le = max(said)
                nxt = min((w["s"] for w in words if w["s"] >= le and w["e"] > e9), default=None)
                far = min(off + v.duration - 0.1, le + SETTLE + 0.2)
                e10 = settle_end(e9, le, nxt, [(t + off, y) for t, y in lens_yaw(v, e9 - 0.6 - off, far - off)])
                if e10 > e9 + 0.05:
                    log(f"    ending held {e10 - e9:.1f} s longer, until the speaker is back on the lens")
                    segs[-1] = (s9, e10)
                break
    start, end = min(a for a, _ in pieces), max(b for _, b in pieces)      # pieces can come in any order
    # they turn away on the first line: let the picture start on their eyes, silent until the first word
    sound_from = segs[0][0] if segs else 0.0
    # "room" lines are seen on camera B's whole picture: the host is showing the place (or looks into that camera)
    pulls = stretches(clip.get("pull_back"), sents) if angle_b else []     # these open up to the whole place on the last word
    splits = stretches(clip.get("split"), sents) if angle_b else []        # the place above, the host's face below
    room = stretches(clip.get("room"), sents) + pulls + splits if angle_b else []
    for v, off in [] if any(a - 0.1 <= sound_from + 0.3 <= b for a, b in room) else sources:
        if segs and off + 0.6 <= sound_from and sound_from + 1.1 <= off + v.duration:
            try:
                lead = eye_lead(sound_from, [(t + off, y) for t, y in
                                              lens_yaw(v, sound_from - 0.55 - off, sound_from + 1.1 - off, 12.0)])
                lead = lead or blink_lead(sound_from, [(t + off, y) for t, y in
                                                       eyes_open(v, sound_from - 0.4 - off, sound_from + 0.25 - off)])
            except Exception as e:                # only a nicer opening: never a reason to stop
                log(f"    (opening left as it was: {e})")
                lead = 0.0
            if lead:
                log(f"    picture starts {lead:.1f} s before the first word, on the speaker's eyes")
                segs[0] = (sound_from - lead, segs[0][1])
            break
    segs = [within(a, b, [(off, off + v.duration) for v, off in sources]) for a, b in segs]
    emph = [(sents[i]["s"], sents[i]["e"]) for i in clip.get("emphasis") or [] if i in sents]
    # "wide" lines are played on the full frame: he's showing the room, or his hands are the point
    wide = stretches(clip.get("wide"), sents)
    # "side" lines are seen from camera B: something in camera A's picture pulls the eye (a hand on the mic, a glance off)
    side = stretches(clip.get("side"), sents) if angle_b else []
    # "lens" lines (the personal ones) stay on the camera they look into, and so do held pauses
    lens = held + stretches(clip.get("lens"), sents) if angle_b else []
    shots = shots_for(segs, emph + wide + side + room + lens)
    for sh in shots:
        mid = (sh["s"] + sh["e"]) / 2
        sh["emph"] = any(x - 0.1 <= mid <= y + 0.2 for x, y in emph)
        sh["room"] = any(x - 0.1 <= mid <= y + 0.2 for x, y in room)
        sh["side"] = sh["room"] or any(x - 0.1 <= mid <= y + 0.2 for x, y in side)
        sh["lens"] = any(x - 0.1 <= mid <= y + 0.2 for x, y in lens)
    cdir = work / f"short{n:02d}"
    cdir.mkdir(parents=True, exist_ok=True)

    def source(t0, t1, k=0):
        for v, off in (sources if k == 0 else angle_b):
            if off - 0.01 <= t0 and t1 <= off + v.duration + 0.01:
                return v, off
        raise RuntimeError(f"no video covers {t0:.2f}-{t1:.2f}s")

    two_cam = bool(angle_b)
    if two_cam:
        shots = split_for_angles(shots, words)
    angles = choose_angles(shots, two_cam, str(clip.get("mood") or ""))
    look = look or clip.get("look") or ("studio" if two_cam else "phone")
    grade, calm = LOOKS.get(look, LOOKS["phone"])
    if clip.get("calm_wall") is not None:
        calm = bool(clip["calm_wall"])
    cams = [sources] + ([angle_b] if two_cam else [])

    def faces(srcs):
        smp, fnd = [], 0
        for v, off in srcs:
            mine = [(a, b) for a, b in segs if off - 0.01 <= a and b <= off + v.duration + 0.01]
            if not mine:
                continue
            for g0, g1 in clusters(mine):
                lo, hi = max(off, g0 - 0.5), min(off + v.duration, g1 + 0.5)
                tr = _cached_track(v.path, lo - off, hi - off, cdir,
                                   [{**w, "s": w["s"] - off, "e": w["e"] - off} for w in words if lo <= w["s"] <= hi])
                smp += [(t + off, d) for t, d in tr]
                fnd += sum(1 for _, d in tr if d)
        smp.sort(key=lambda x: x[0])
        return smp, fnd

    cam_samples, cam_cx = [], []
    for k, srcs in enumerate(cams):
        smp, fnd = faces(srcs)
        log(f"    camera {'AB'[k]}: face found in {fnd}/{len(smp)} sampled frames")
        cam_samples.append(smp)
        cam_cx.append(_face_stats(smp, start, end)[0])
    if two_cam and len(cam_samples) > 1:
        # camera B is only worth cutting to if it frames him like A does: a B shot that's much tighter
        # reads as the odd close-up the quality gate holds back, and a crown near the top gets cut off
        bh = [d[2] for _, d in cam_samples[1] if d]
        by = [d[1] - d[2] / 2 for _, d in cam_samples[1] if d]
        if bh:
            fh_b, top_b = float(np.median(bh)), float(np.percentile(by, 10))
            if fh_b > 0.36 or top_b - 0.4 * fh_b < 0.02:
                log(f"    camera B is too tight for vertical shorts (face {fh_b * 100:.0f}% of the frame height): "
                    "this short stays on camera A")
                two_cam = False
                angles = [0] * len(shots)
    people_mode = any(d and len(d) > 3 for _, d in cam_samples[0])
    if people_mode:
        shots = split_at_speakers(shots, cam_samples[0])
        angles = choose_angles(shots, two_cam, str(clip.get("mood") or ""))
        log(f"    several people on camera A: framing follows who's talking ({len(shots)} shots)")

    # a camera that is already close leaves no room to go closer: the held tighter frame shrinks to what fits, known
    # before anything is rendered instead of found by the check afterwards
    near = _face_stats(cam_samples[0], start, end)[2] if any(d for _, d in cam_samples[0]) else 0.0
    emph_zoom, push_most = emphasis_room(near, float(clip.get("emph_zoom") or EMPH_ZOOM),
                                         float(clip["push"]) if clip.get("push") is not None else PUSH)
    if emph_zoom < 1.03:
        for sh in shots:
            sh["emph"] = False

    # shots in a row on the same camera and framing are one take to the viewer: one window and one push that
    # carries on through the cuts. (A push that starts again at each cut makes even a matched cut jump.)
    def key(i):
        sh = shots[i]
        mid = (sh["s"] + sh["e"]) / 2
        return angles[i], sh["emph"], sh.get("room"), any(x - 0.1 <= mid <= y + SETTLE for x, y in wide)
    take, i = {}, 0
    while i < len(shots):
        j = i
        while j + 1 < len(shots) and key(j + 1) == key(i):
            j += 1
        whole = max(0.04, sum(x["e"] - x["s"] for x in shots[i:j + 1]))
        at = 0.0
        for k in range(i, j + 1):
            d = shots[k]["e"] - shots[k]["s"]
            take[k] = (shots[i]["s"], shots[j]["e"], whole, at / whole, min(1.0, (at + d) / whole))
            at += d
        i = j + 1

    parts, jobs, remap, pos, home_face = [], [], [], 0.0, None
    for i, sh in enumerate(shots):
        fa, fb = round(sh["s"] * FPS), round(sh["e"] * FPS)
        nf = fb - fa
        if nf < 2:
            continue
        z0 = emph_zoom if sh["emph"] else BASE_ZOOM
        d = nf / FPS
        pmax = push_most
        t_from, t_to, whole, p_from, p_to = take[i]
        push = pmax * min(1.0, whole / 6.0) if not sh["emph"] else min(0.03, pmax) * min(1.0, whole / 4.0)
        k = angles[i]
        vid, off = source(fa / FPS, fb / FPS, k)
        head = float(clip.get("headroom") or HEADROOM)
        show = any(x - 0.1 <= (sh["s"] + sh["e"]) / 2 <= y + SETTLE for x, y in wide) and not sh["lens"]
        win = window(cam_samples[k], t_from, t_to, vid, z0, cam_cx[k], head,
                     0.01 if show else home_face if k and home_face else None,
                     min(1.6, float(clip.get("wide_zoom") or 0)) if show else 0.0)
        if k and sh.get("room"):
            win = window(cam_samples[k], t_from, t_to, vid, 1.0, cam_cx[k], head, 0.01, 1.0)
            vid = copy.copy(vid)
            vid.look = room_look(vid.look or "")
            # room_face: how far across the frame the face sits (0 to 1), to leave space for what they show
            at = float(np.clip(win["x"] + (win["fx"] - float(clip.get("room_face") or win["fx"])) * win["w"], 0, vid.width - win["w"]))
            moved = (win["x"] - at) / win["w"]
            win.update(x=at, fx=win["fx"] + moved, px=float(np.clip(win["px"] + moved, 0, 1)))
        elif not show:
            win = clear_badge(win, cam_samples[k], [(x["s"], x["e"]) for x, g in zip(shots, angles) if g == k], vid, 1 + push)
        if k == 0 and not sh["emph"] and not show:
            home_face = win["fh"]
        pull = [b for a, b in pulls if sh.get("room") and k and a - 0.1 <= (sh["s"] + sh["e"]) / 2 <= b + SETTLE]
        if sh.get("room") and k and any(a - 0.1 <= (sh["s"] + sh["e"]) / 2 <= b + SETTLE for a, b in splits):
            host_v, host_off = source(fa / FPS, fb / FPS, 0)
            jobs.append(partial(render_split, vid, fa / FPS - off, host_v, fa / FPS - host_off, nf,
                                _face_stats(cam_samples[0], t_from, t_to), float(clip.get("split_at", 0.5)), None, grade))
        else:
            jobs.append(partial(render_pull, vid, fa / FPS - off, nf, win, pull[0] - PULL_LEAD - fa / FPS,
                                float(clip.get("pull_face") or clip.get("room_face") or 0.5), None, grade) if pull else
                        partial(render_shot, vid, fa / FPS - off, nf, win, 1 + push * p_to, None, grade, calm, 1 + push * p_from))
        parts.append(cdir / shot_name(jobs[-1]))
        remap.append((fa / FPS, fb / FPS, pos))
        pos += nf / FPS
    todo = {p: j for p, j in zip(parts, jobs) if not p.exists()}
    if len(todo) < len(set(parts)):
        log(f"    {len(set(parts)) - len(todo)} of {len(set(parts))} shots already made")
    together([partial(make_shot, j, p) for p, j in todo.items()], 1 if calm else 0)
    for old in cdir.glob("shot*.mp4"):                    # shots of an edit that's gone
        if old not in parts:
            old.unlink()
    length = pos
    lst = cdir / "list.txt"
    lst.write_text("".join(concat_line(p.resolve()) for p in parts))
    video = cdir / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video)])
    rest = max(0.0, min(1.5, float(clip.get("end_still") or 0.0)))
    if rest:                 # the ending rests on its last frame: room to breathe, without what they did next
        resting = cdir / "video-rest.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", f"tpad=stop_mode=clone:stop_duration={rest:.3f}",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", "-r", str(FPS), str(resting)])
        video = resting
        length += rest

    def clip_time(t):
        for a, b, p0 in remap:
            if a - 0.02 <= t <= b + 0.02:
                return p0 + max(0.0, t - a)
        return None

    # cutaways to his real screens (plan "broll"): the voice keeps going underneath
    brolls = []
    for br in clip.get("broll") or []:
        at = clip_time(sents[br["at"]]["s"] if isinstance(br["at"], int) and br["at"] in sents else float(br["at"]))
        if at is None:
            log(f"    b-roll at {br['at']} is outside the kept lines: skipped")
            continue
        brolls.append((at, min(float(br.get("dur", 2.0)), length - at), br))
    if brolls:
        ins, chainv, last = ["-i", str(video)], [], "0:v"
        for j, (at, dur, br) in enumerate(brolls):
            ins += ["-ss", f"{float(br.get('from', 0)):.2f}", "-t", f"{dur:.2f}", "-itsoffset", f"{at:.3f}",
                    "-i", str(br["video"])]
            chainv.append(f"[{j + 1}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                          f"setsar=1,format=yuv420p[b{j}];"
                          f"[{last}][b{j}]overlay=enable='between(t,{at:.3f},{at + dur:.3f})':eof_action=pass[o{j}]")
            last = f"o{j}"
        withb = cdir / "video-broll.mp4"
        run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", ";".join(chainv), "-map", f"[{last}]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-r", str(FPS), str(withb)])
        video = withb

    cw = []
    for n_w, w in enumerate(words):
        m = (w["s"] + w["e"]) / 2
        for i, (a, b, p0) in enumerate(remap):
            # pieces can play in another order than they were recorded, so what is silent is silent in its own piece
            # only: the beat before the first line, and the sound after the last one
            if i == 0 and m < sound_from and a < sound_from - 0.05 or \
                    i == len(remap) - 1 and mute_at is not None and max(m, w["s"]) >= mute_at:
                continue
            if a <= m < b:
                cw.append({**w, "n": n_w, "s": max(0.0, w["s"] - a + p0), "e": min(p0 + b - a, w["e"] - a + p0)})
                break
    cw.sort(key=lambda w: w["s"])     # pieces can come in a different order from the recording
    cw = close_sentences(cw, words)
    if cw and cw[0]["w"][:1].islower():   # a short that starts partway into a sentence still starts with a capital
        cw[0] = {**cw[0], "w": cw[0]["w"][:1].upper() + cw[0]["w"][1:]}
    # lines that ask for it play slower or faster ("Should I slow down?"): picture, voice and captions together
    spans, voice_length = tempo_spans(clip.get("tempo"), sents, cw, remap, length), length
    if spans:
        video = retime(video, cdir / "video-tempo.mp4", spans, length, True)
        length = tempo_time(length, spans)
        cw = [{**w, "s": tempo_time(w["s"], spans), "e": tempo_time(w["e"], spans)} for w in cw]

    def heard(a0, b0):
        got = on_clip(a0, b0, remap)
        return got and (tempo_time(got[0], spans), tempo_time(got[1], spans))
    ass = cdir / "captions.ass"
    ass.write_text(caption_ass(cw, length, clip.get("keywords"), bool(clip.get("launch")),
                               cw[-1]["e"] if cw else None, None,     # one layer of writing: captions only
                               max_chars=int(clip.get("cap_chars") or 19), hook_y=int(clip.get("hook_y") or HOOK_Y),
                               min_page=float(clip.get("cap_min_page") or 0.0), cuts=[tempo_time(p0, spans) for _, _, p0 in remap[1:]],
                               held=[x for x in (heard(*sp) for sp in stretches(clip.get("hold"), sents)) if x]))

    # the voice on the short's own clock, as its own file: the music is set against it
    chain, labels = [], []
    for i, (a, b, _) in enumerate(remap):
        dd = b - a
        fo, fd = dd - 0.018, 0.018
        if i == len(remap) - 1 and mute_at is not None and b > mute_at:        # the end beat: their next words are never heard
            fo, fd = max(0.0, min(dd - 0.04, mute_at - a - 0.04)), 0.04
        chain.append(f"[0:a]atrim={a + audio_offset:.4f}:{b + audio_offset:.4f},asetpts=PTS-STARTPTS,"
                     + (f"volume=0:enable='lt(t,{sound_from - a:.3f})'," if i == 0 and a < sound_from - 0.05 else "")
                     + f"afade=t=in:d=0.012,afade=t=out:st={fo:.4f}:d={fd}[a{i}]")
        labels.append(f"[a{i}]")
    voice = voice or clip.get("voice") or ("mv7" if two_cam else "phone")
    notch = hum_notches(audio, start + audio_offset, end + audio_offset,
                        (room_tone[0] + audio_offset, room_tone[1] + audio_offset) if room_tone else None)
    if notch:
        log(f"    hum removed: {notch.count('bandreject')} narrow notch(es)")
    vchain = ",".join(x for x in (f"volume={talk_gain_file(audio, start + audio_offset, end + audio_offset):.1f}dB", notch, VOICE_CHAINS.get(voice, VOICE_CHAINS["phone"]), LOUD) if x)
    chain.append("".join(labels) + f"concat=n={len(labels)}:v=0:a=1,{vchain},aresample=48000,"
                 "aformat=channel_layouts=stereo" + (",apad" if rest else "") + "[voice]")
    vwav = cdir / "voice.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(audio), "-filter_complex", ";".join(chain), "-map", "[voice]",
         "-t", f"{voice_length:.3f}", str(vwav)])
    soften_file(vwav)
    if spans:
        retime(vwav, cdir / "voice-tempo.wav", spans, voice_length, False).replace(vwav)
    last_word = max((w["e"] for w in cw), default=None)
    music = None
    if (clip.get("music") or "bed") != "none":
        # the build peaks on the best line, which the picking rules put last: where the last sentence starts
        ends = [j for j, w in enumerate(cw[:-1]) if _sentence_end(w["w"])]
        peak = cw[ends[-1] + 1]["s"] if ends else 0.7 * (last_word or length)
        # a tender clip's key line is said into silence, unless it's the one the music lands on ("hush" says otherwise)
        quiet = clip.get("hush", (clip.get("emphasis") or []) if clip.get("mood") == "tender" else [])
        hush = [h for h in (heard(a0, b0) for a0, b0 in stretches(quiet, sents)) if h and h[1] < peak + 0.1]
        hush = [(a - 0.4, b + 0.7) for a, b in hush] + held_silence(cw, [h for h in (heard(*sp) for sp in stretches(
            clip.get("hold"), sents)) if h])
        music = music_bed(length, vwav, cdir, peak, last_word or length, clip.get("mood") or "lift",
                          float(clip.get("music_db") or 0.0), bool(clip.get("launch")), hush)
    out_at = min(length - 0.1, max(length - 0.35, (last_word or 0.0) + 0.25))   # never fade the last word
    shade = None if clip.get("caption_shade") is False else caption_shade(video, cdir / "shade.png")
    lit = shade_filter("[0:v]", f"[{4 if music else 3}:v]", "[lit];[lit]") if shade else "[0:v]"
    fc = (f"{lit}ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[g];"
          f"[2:v]scale={BADGE_SIZE}:{BADGE_SIZE}:flags=lanczos,format=rgba[pba];"
          f"[g][pba]overlay=x={BADGE_X}:y={BADGE_Y}:shortest=1[v];")
    # a slowed or sped line can leave the voice a hair short: the sound still runs as long as the picture, or the
    # music would stop dead before its fade
    full = f"[1:a]apad=whole_dur={length:.3f}"
    if music:
        fc += (f"[3:a]volume={music['gain_db']:.2f}dB[mu];{full}[vo];[vo][mu]amix=inputs=2:normalize=0:duration=first,"
               f"afade=t=out:st={out_at:.2f}:d={length - out_at:.2f},aresample=48000[aout]")
    else:
        fc += f"{full},afade=t=out:st={out_at:.2f}:d={length - out_at:.2f},aresample=48000[aout]"
    final = out_dir / f"{name}.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(vwav), "-loop", "1", "-i", str(BADGE),
         *(["-i", str(music["file"])] if music else []), *(["-loop", "1", "-i", str(shade)] if shade else []),
         "-filter_complex", fc, "-map", "[v]", "-map", "[aout]", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-map_metadata", "-1", "-movflags", "+faststart",
         "-t", f"{length:.3f}", str(final)])
    _hit_loudness(final, cdir)
    lost = []
    try:
        import subprocess
        lo, hi = max(0.0, segs[0][0] - 1), segs[-1][1] + 1
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, lo + audio_offset):.3f}", "-t", f"{hi - lo:.3f}",
                              "-i", str(audio), "-ac", "1", "-ar", "8000", "-af", "highpass=f=90", "-f", "f32le", "-"],
                             capture_output=True).stdout
        if len(pieces) == 1:                      # lines joined from different moments leave the rest out on purpose
            lost = lost_voice(segs, words, stretches(clip.get("drop_sentences"), sents),
                              np.frombuffer(raw[:len(raw) // 4 * 4], np.float32), max(0.0, lo + audio_offset) - audio_offset)
    except Exception as e:
        log(f"    (not checked for lost words: {e})")
        lost = None
    thumb = out_dir / f"{name}.jpg"
    end_t = cw[-1]["e"] + 0.2 if cw else 0.3
    make_cover(video, cover_moment(video, length, stillest_moment(video, min(end_t, length - 0.6), length - 0.1)), clip.get("hook") or clip.get("title") or "", thumb, cdir)
    log(f"    {sum(b - a for a, b in pieces):.1f}s of talk -> {length:.1f}s, {len(segs)} pieces, {len(parts)} shots")
    return {**clip, "file": final.name, "thumbnail": thumb.name, "length": round(length, 2),
            "source_length": round(end - start, 2), "jump_cuts": max(0, len(segs) - 1), "shots": len(parts),
            "lost_voice": lost, "style": "human", "angles": sorted({a + 1 for a in angles}), "cameras": 2 if two_cam else 1, "look": look, "voice": voice,
            "music": music["mood"] if music else "none",
            "source_face": round(near, 3),
            # for the quality check (clipengine.quality); render.py takes it out before the report is saved
            "_qa": {"ass": str(ass), "words": cw, "cdir": str(cdir),
                    "plan_words": [w for w in words if any(a <= (w["s"] + w["e"]) / 2 <= b and (
                        (a, b) != segs[-1] or mute_at is None or max(w["s"], (w["s"] + w["e"]) / 2) < mute_at) for a, b in segs)],
                    **({"voice_stem": str(vwav), "music_stem": str(music["file"]), "music_gain_db": music["gain_db"],
                        "music_gap": music["gap_db"], "talk_end": last_word} if music else {})}}
