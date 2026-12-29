"""A finished, watchable full episode from one take.

    python -m clipengine.episode <video> --clips <Clips folder> --plan episode.json

Needs the clip engine's output first (transcript.json and hook-cold-open.mp4 in the
Clips folder). Writes, into that folder:
  episode.mp4                 cold open, title card, tight edit with graphics, outro
  episode-thumbnail.png       is made separately (see thumbnail.py)
  episode.srt                 subtitles for the edited episode
  episode-chapters.txt        YouTube chapters
  episode - Final Cut.fcpxml  the edit, pointing at the original camera file

The tight edit: long silences are shortened (not removed), every jump cut changes
framing (wide / closer) so it reads as a two-camera shoot, and the cut points land
on the quietest moment near each pause so no breath or word is clipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
import tempfile
import wave
from itertools import groupby
from pathlib import Path

import numpy as np

from . import broll, captions, cues, journey, playbook
from .brand import fit_pct, DISPLAY_FONT, BODY_FONT, SHOW_NAME, TITLE_LINES, TAGLINE, SITE_LABEL, ass_color, BLACK, CREAM, RED, FONTS_DIR, ffmpeg_color, BADGE, badge_overlay
from .media import color_match, file_key, movavg, probe, room_look, run, shot_name, together
from .reframe import whole_track
from .sync import find_offset
from .render import _ass_path, concat, finished_encode_args, join_finished
from .voice import CEILING, soften_s, talk_gain

FPS = 30
W, H = 1920, 1080
SR = 48000

LONG_GAP = 0.40     # pauses longer than this get cut down (jump cut)
UNHURRIED = 1.7     # in lines the plan calls unhurried, pauses up to this long play as they were
KEEP_TAIL = 0.12    # silence kept after the last word before a cut
KEEP_LEAD = 0.14    # silence kept before the first word after a cut
B_AFTER = 14.0      # with a second camera: once the first has been up this long, the next new thought may go to it
B_SIDE = 7.0        # ...and less when it only ever sees the host from the side: nobody is looked at there
B_MIN, B_STAY = 4.0, 12.0   # B holds at least about this long (a flash of another angle looks like a mistake), at most this
B_FLASH = 2.5       # A for less than this between two turns on B is a flash too
MIN_HOLD = 5.0      # a framing stays at least this long before a new thought may change it
MAX_SHOT = 11.0     # longest single framing before a camera change


# ---------- audio helpers ----------

# Pro voice polish before the compressor (2026-12-09, for the basement studio): rumble and furnace
# hum below 80 Hz out, gentle noise reduction that follows the room's noise floor, a little less
# boxiness (250 Hz) and a little more presence (3.5 kHz) on the MV7+. Harsh "s" sounds are softened before it (voice.soften_s).
VOICE_POLISH = ("highpass=f=80:poles=2,afftdn=nr=8:nf=-50:tn=1,"
                "equalizer=f=300:t=q:w=1.2:g=-2.5,equalizer=f=2600:t=q:w=0.9:g=2.5")


LEVELLER = "acompressor=threshold=-22dB:ratio=2.5:attack=8:release=180:makeup=2"


def polished(voice: np.ndarray, work: Path) -> np.ndarray:
    """The episode's own voice sound, for the cold open: the same voice before and after the title."""
    a, b = work / "voice-plain.wav", work / "voice-polished.wav"
    write_wav(a, voice * min(10 ** (talk_gain(voice, SR) / 20), 0.98 / max(float(np.abs(voice).max()), 1e-6)))
    run(["ffmpeg", "-y", "-v", "error", "-i", str(a), "-af", f"{VOICE_POLISH},{LEVELLER}", "-ac", "1", "-ar", str(SR),
         "-c:a", "pcm_s16le", str(b)])
    with wave.open(str(b)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    return np.pad(x, (0, max(0, len(voice) - len(x))))[:len(voice)]


def load_audio(path: Path, work: Path) -> np.ndarray:
    work.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r'[^A-Za-z0-9]+', '-', Path(path).name)
    wav = work / f"voice48k-{re.sub(r'[^A-Za-z0-9]+', '-', file_key(path))}.wav"     # this exact file, not just its name
    if not wav.exists():
        for old in work.glob(f"voice48k-{slug}*.wav"):
            old.unlink()
        part = wav.with_suffix(".part.wav")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR),
             "-af", "highpass=f=70", str(part)])
        part.replace(wav)
    with wave.open(str(wav)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    return x


def voice_track(video: Path, clips: Path, work: Path, audio_arg: str | None = None):
    """The voice, on the camera's clock: the mic (Take One's MV7+ track) the clip engine used, if any,
    lined up by sound; else the camera's own sound. Returns (samples, mic path, offset, used the mic)."""
    made = json.loads((clips / "clips.json").read_text()) if (clips / "clips.json").exists() else {}
    a_path = Path(audio_arg) if audio_arg else (Path(made["audio"]) if made.get("audio") and Path(made["audio"]).exists() else None)
    if a_path and a_path.resolve() != Path(video).resolve():
        a_off, conf = find_offset(Path(video), a_path, work)
        if conf >= 4:
            audio = load_audio(a_path, work)
            n = int(round(a_off * SR))             # audio time = camera time + a_off
            audio = audio[n:] if n >= 0 else np.concatenate([np.zeros(-n, np.float32), audio])
            print(f"sound: {a_path.name}, lined up at {a_off:+.3f}s")
            return audio, a_path, a_off, True
        print(f"sound: weak match with {a_path.name} ({conf:.1f}); using the camera's own sound")
    return load_audio(Path(video), work), a_path, 0.0, False


def write_wav(path: Path, x: np.ndarray, channels: int = 1) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def real_edges(words: list[dict], audio: np.ndarray) -> list[dict]:
    """The transcript's words with their edges where the voice really starts and stops (see shorts.snug_words)."""
    from .shorts import snug_to
    n = len(audio) // 6 * 6                                  # 48 kHz -> 8 kHz
    x = audio[:n].reshape(-1, 6).mean(axis=1).astype(np.float32)
    return snug_to(words, x, 0.0, 0.0, len(x) / 8000)


def quietest(x: np.ndarray, t: float, lo: float, hi: float) -> float:
    """Time of the quietest 20 ms window in [t-lo, t+hi]."""
    a, b = int(max(0, t - lo) * SR), int(min(len(x) / SR, t + hi) * SR)
    if b - a < 2000:
        return t
    win = 960
    seg = x[a:b]
    n = (len(seg) - win) // 240
    if n <= 0:
        return t
    rms = np.array([np.sqrt(np.mean(seg[i * 240:i * 240 + win] ** 2)) for i in range(n)])
    i = int(np.argmin(rms))
    return (a + i * 240 + win / 2) / SR


# ---------- the edit ----------

# a pause in a conversation is part of it: a long one is shortened, in proportion, never to nothing
# (every pause cut to the same quarter second reads as "machine-gun" talk)
EP_PAUSE = 1.0
# where lines were left out, a finished thought still gets a breath before the next one
TURN_PAUSE = 0.75


def end_hold(words: list[dict], last: dict, most: float = 1.8) -> float:
    """How long the picture stays after the very last word: the look that follows it is part of the ending, for as
    long as nothing else is said (a left-out word after it is never let in)."""
    nxt = min((w["s"] for w in words if w["s"] >= last["e"] - 0.01 and w is not last), default=None)
    return most if nxt is None else max(0.2, min(most, nxt - last["e"] - 0.3))


def plan_edit(words: list[dict], sents: list[dict], drop: set[int], audio: np.ndarray, end_t: float,
              video: "VideoInfo | None" = None, hold=(), keep: Path | None = None,
              end_rest: float = 1.8, unhurried=()) -> list[dict]:
    """Pieces of the source to keep, in order: [{s, e}] in source seconds. hold: sentences whose pauses, inside
    them and right after them, are the point (a joke's timing, a hard thing sinking in), so they play whole.
    unhurried: sentences where the host is thinking out loud: pauses up to UNHURRIED play as they were, so the talk
    keeps its own pace instead of a cut every two seconds. Longer ones are still shortened."""
    held = [(words[s["w0"]]["s"], words[s["w1"]]["e"]) for s in sents if s["id"] in set(hold)]
    slow = [(words[s["w0"]]["s"], words[s["w1"]]["e"]) for s in sents if s["id"] in set(unhurried)]
    keep_words = []
    for s in sents:
        if s["id"] in drop:
            continue
        keep_words.extend(words[s["w0"]:s["w1"] + 1])
    keep_words.sort(key=lambda w: w["s"])
    # sentences that were dropped leave a hole: treat it as a long gap
    pieces, cur_s = [], keep_words[0]["s"] - KEEP_LEAD
    for a, b in zip(keep_words, keep_words[1:]):
        gap = b["s"] - a["e"]
        dropped_between = any(w["s"] > a["e"] and w["e"] < b["s"] for w in words)
        if not dropped_between and any(x - 0.01 <= a["s"] and a["e"] <= y + 0.01 for x, y in held):
            continue
        if not dropped_between and gap <= UNHURRIED and any(x - 0.01 <= a["s"] and a["e"] <= y + 0.01 for x, y in slow):
            continue
        if gap > LONG_GAP or dropped_between:
            cut_out = quietest(audio, a["e"] + KEEP_TAIL, 0.08, 0.12)
            cut_in = quietest(audio, b["s"] - KEEP_LEAD, 0.12, 0.08)
            if dropped_between:
                # the left-out words can run right up to the kept ones: never let their first or last sound in
                gone = [w for w in words if w["s"] >= a["e"] - 0.01 and w["e"] <= b["s"] + 0.01 and w is not a and w is not b]
                if gone and gone[0]["s"] - a["e"] < KEEP_TAIL + 0.1:
                    cut_out = quietest(audio, a["e"], 0.04, max(0.03, min(0.12, gone[0]["s"] - a["e"] + 0.05)))
                if gone and b["s"] - gone[-1]["e"] < KEEP_LEAD + 0.1:
                    cut_in = quietest(audio, b["s"], 0.03, min(0.2, 0.4 * (b["e"] - b["s"])))
            if cut_in - cut_out > 0.12:
                pieces.append({"s": cur_s, "e": cut_out})
                cur_s = cut_in
    pieces.append({"s": cur_s, "e": min(end_t, keep_words[-1]["e"] + end_hold(words, keep_words[-1], end_rest))})
    if video is not None and len(pieces) > 1:
        from .shorts import breathe, pose_frames
        try:
            pics = pose_frames([(video, 0.0)], pieces[0]["s"], pieces[-1]["e"], fps=10, keep=keep)
        except Exception as e:                      # only makes the cuts smoother: never a reason to stop
            print(f"  (cuts placed by sound only: {e})")
            pics = None
        segs = breathe([(p["s"], p["e"]) for p in pieces], words, EP_PAUSE, pics, LONG_GAP, fps=10, turn=TURN_PAUSE)
        pieces = [{"s": a, "e": b} for a, b in segs]
    # snap to frames
    out = []
    for p in pieces:
        s = round(max(0, p["s"]) * FPS) / FPS
        e = round(p["e"] * FPS) / FPS
        if e - s >= 2 / FPS:
            out.append({"s": s, "e": e})
    return out


def close_through(emphasis: list[int], hold, by_id: dict, words: list[dict]) -> list[tuple[float, float]]:
    """The key lines' times for the framing. When the pause after one is held, the close picture holds with it:
    pulling back on the line's last word takes the weight out of the silence."""
    out = []
    for i in emphasis:
        if i not in by_id:
            continue
        a, b = by_id[i]["s"], by_id[i]["e"]
        nxt = min((w["s"] for w in words if w["s"] > b + 0.05), default=b)
        out.append((a, max(b, nxt - 0.4) if i in set(hold) else b))
    return out


def plan_shots(pieces: list[dict], words: list[dict], emphasis_times: list[tuple[float, float]]) -> list[dict]:
    """Split pieces into shots; every jump cut and every ~8-11 s changes framing."""
    shots = []
    for p in pieces:
        bounds = [p["s"]]
        # natural pause points inside a long piece
        pauses = [(a["e"] + b["s"]) / 2 for a, b in zip(words, words[1:])
                  if p["s"] + 4 < a["e"] < p["e"] - 3 and (b["s"] - a["e"] > 0.18 or re.search(r"[.?!,]$", a["w"]))]
        t = p["s"]
        # LF-PACE-VARY: real edits vary their shot lengths (film research: a 1/f pattern), so each shot
        # aims for its own length in 6.5-10.5 s instead of a fixed ~8.5 s timer. Seeded by the piece's
        # time: the same plan always cuts the same way.
        rng = random.Random(int(p["s"] * 1000))
        while p["e"] - t > MAX_SHOT + 3:
            cands = [x for x in pauses if t + 6 <= x <= t + MAX_SHOT]
            if not cands:
                # no pause in the window: cut at the next one after it (was: stop cutting, which left
                # the rest of a long piece, sometimes minutes, on one framing)
                cands = [x for x in pauses if x > t + MAX_SHOT][:1]
                if not cands:
                    break
            aim = t + rng.uniform(6.5, 10.5)
            t = round(min(cands, key=lambda x: abs(x - aim)) * FPS) / FPS
            bounds.append(t)
        # a line that matters gets its own framing, from its first word to its last
        for es, ee in emphasis_times:
            for t in (es - 0.06, ee + 0.3):
                t = round(t * FPS) / FPS
                if p["s"] + 0.7 < t < p["e"] - 0.7 and all(abs(t - x) > 0.7 for x in bounds):
                    bounds.append(t)
        bounds = sorted(bounds)
        bounds.append(p["e"])
        for a, b in zip(bounds, bounds[1:]):
            before = [w for w in words if w["e"] <= a + 0.05]
            shots.append({"s": a, "e": b, "jump": a == p["s"],
                          "thought": not before or bool(re.search(r"[.?!]$", before[-1]["w"])),
                          "breath": bool(before) and bool(re.search(r"[,;:]$", before[-1]["w"]))})
    # framing: alternate wide / medium; emphasis lines go tight
    look = ["wide", "medium"]
    k, held = 0, 0.0
    for i, sh in enumerate(shots):
        tight = any(es - 0.3 <= (sh["s"] + sh["e"]) / 2 <= ee + 0.3 for es, ee in emphasis_times)
        prev = shots[i - 1] if i else None
        # the camera changes on a new thought, after the last one has had time to land. A cut inside a thought
        # keeps the framing: it was placed where the pose matches, so it needs no zoom to hide it.
        # (a very long sentence may change it at a comma, so one picture never sits there for half a minute)
        turn = sh["thought"] or (sh["breath"] and held > 11.0)
        if prev and not (tight and prev["frame"] != "tight") and (held < MIN_HOLD or not turn) \
                and not (prev["frame"] == "tight" and not tight and sh["thought"]):
            sh["frame"], sh["same"] = prev["frame"], True
            held += sh["e"] - sh["s"]
            continue
        held = sh["e"] - sh["s"]
        sh["frame"] = "tight" if tight and (sh["e"] - sh["s"]) < 14 else look[k % 2]
        k += 1
        # never the same framing twice in a row
        if prev and prev["frame"] == sh["frame"]:
            sh["frame"] = "medium" if sh["frame"] != "medium" else "wide"
    return shots


ZOOM = {"wide": 1.0, "medium": 1.22, "tight": 1.42, "xtight": 1.8}


def assign_cameras(shots: list[dict], b_offset: float | None, b_duration: float, stay: float = B_STAY,
                   lens: list[tuple[float, float]] | None = None, side: list[tuple[float, float]] | None = None) -> int:
    """With a second camera, the edit moves between camera A (wide, medium, tight) and the side camera.
    B comes in on a new thought once A has been up for B_AFTER seconds, stays about `stay` seconds at most (a longer
    thought goes back to A at its next cut), and never has the show's first or last thought or a line framed tight:
    those are said to the viewer, so they belong on the lens the host looks into. lens: more moments (source time)
    that stay on A. side: moments the plan wants on B, whatever the clock says. Returns how many shots went to B."""
    n, on_a, on_b = 0, 0.0, 0.0
    groups = []                                     # shots in one thought and framing move together
    for sh in shots:
        sh["cam"] = "a"
        if groups and sh.get("same"):
            groups[-1].append(sh)
        else:
            groups.append([sh])
    length = lambda sh: sh["e"] - sh["s"]  # noqa: E731
    to_lens = lambda sh: any(min(sh["e"], b) - max(sh["s"], a) > 0.2 for a, b in lens or [])  # noqa: E731
    rolls = lambda sh: b_offset is not None and sh["s"] + b_offset >= 0 and sh["e"] + b_offset <= b_duration - 0.05  # noqa: E731
    asked = lambda sh: sum(max(0.0, min(sh["e"], b) - max(sh["s"], a)) for a, b in side or []) > 0.5 * length(sh)  # noqa: E731
    for g, group in enumerate(groups):
        ok = b_offset is not None and 0 < g < len(groups) - 1 and group[0]["frame"] not in ("tight", "xtight")
        k = 0
        while k < len(group):
            if rolls(group[k]) and asked(group[k]):
                group[k]["cam"], group[k]["frame"] = "b", "wide"
                on_a, on_b, n, k = 0.0, on_b + length(group[k]), n + 1, k + 1
                continue
            # a new thought may go to B; once A has been up twice as long, so may a cut inside one
            turn = ok and ((k == 0 and (on_a >= B_AFTER or (on_b and on_b < B_MIN))) or on_a >= 2 * B_AFTER)
            take: list[dict] = []
            d = 0.0
            for sh in group[k:] if turn else []:
                # a first shot too short to stand alone may take the next one with it, even a longish one
                most = stay if on_b + d >= B_MIN else stay * 1.5
                if not rolls(sh) or to_lens(sh) or (on_b + d and on_b + d + length(sh) > most):
                    break
                take.append(sh)
                d += length(sh)
            rest = group[k + len(take):]
            left = sum(length(sh) for sh in rest)
            if take and left and left < 1.2 and not any(to_lens(sh) for sh in rest) and on_b + d + left <= stay + 2:
                take, d = take + rest, d + left               # don't leave for a blink
            if take and not on_b and d < 0.6 * min(B_MIN, sum(length(sh) for sh in group)):
                take = []                                     # a flash of another angle looks like a mistake
            if take:
                for sh in take:
                    sh["cam"], sh["frame"] = "b", "wide"
                n += len(take)
                on_a, on_b = 0.0, on_b + d
                k += len(take)
                if k < len(group):                            # back to A for the rest of the thought
                    on_a, on_b = length(group[k]), 0.0
                    k += 1
            else:
                on_a, on_b = on_a + length(group[k]), 0.0
                k += 1
    # A for a blink between two turns on B is a flash, and it usually lands inside a phrase: B simply stays
    i = 0
    while i < len(shots):
        j = i
        while j < len(shots) and shots[j]["cam"] == shots[i]["cam"]:
            j += 1
        run_ = shots[i:j]
        if i and j < len(shots) and run_[0]["cam"] == "a" and sum(length(sh) for sh in run_) < B_FLASH \
                and all(rolls(sh) and not to_lens(sh) and sh["frame"] not in ("tight", "xtight") for sh in run_):
            for sh in run_:
                sh["cam"], sh["frame"] = "b", "wide"
            n += len(run_)
        i = j
    return n


def is_profile(b: "VideoInfo") -> bool:
    """Does the side camera see the host from the side all the time (never looking into it)?"""
    from .shorts import lens_yaw
    seen = []
    for k in range(1, 9):
        t = b.duration * k / 9
        seen += [abs(y) for _, y in lens_yaw(b, t, t + 0.6, 3) if y is not None]
    return len(seen) >= 6 and float(np.median(seen)) > 0.4


def show_grade(video: Path, clips: Path) -> str:
    """The studio's finishing grade, the same one its shorts get, so the show looks like one show. Only for a
    two-camera studio recording: other footage keeps its own look. Starts with a comma, or is empty."""
    from .shorts import LOOKS
    return LOOKS["studio"][0] if find_angle2(video, clips) else ""


def find_angle2(video: Path, clips: Path) -> Path | None:
    """The side phone: the one the clip engine already used (Clips/clips.json), if it's still there."""
    cj = clips / "clips.json"
    if cj.exists():
        try:
            p = json.loads(cj.read_text()).get("second_angle")
        except ValueError:
            p = None
        if p and Path(p).exists() and Path(p).resolve() != Path(video).resolve():
            return Path(p)
    return None


def face_center(samples, t0, t1, src_w, src_h):
    # the host sits still: ignore detections far from where the face usually is (mics, photos on the wall)
    alld = [d for _, d in samples if d]
    if alld:
        mx, my = float(np.median([d[0] for d in alld])), float(np.median([d[1] for d in alld]))
        good = lambda d: abs(d[0] - mx) < 0.08 and abs(d[1] - my) < 0.08
    else:
        good = lambda d: True
    pts = [d for t, d in samples if t0 - 2 <= t <= t1 + 2 and d and good(d)]
    if not pts:
        pts = [d for d in alld if good(d)]
    if not pts:
        return src_w / 2, src_h * 0.4, 0.0      # no face found: no face-based crop
    return (float(np.median([d[0] for d in pts])) * src_w, float(np.median([d[1] for d in pts])) * src_h,
            float(np.median([d[2] for d in pts])) * src_h)


# how big the face should be in each framing (share of the picture's height), as podcasts frame it. A camera
# set far back (a fixed lens, a small room) is cropped in to reach it, never past the source's own detail:
# a crop stays at least the output's width (4K -> at most 2x for 1080p).
FACE = {"wide": 0.25, "medium": 0.32, "tight": 0.40, "xtight": 0.48}
# when the face is small, the framings share the room there is so each still looks different
# (4K for 1080p: wide 1.5x, medium 1.9x, tight 2.3x: the last is a little past 1:1, for a few seconds at a time)
ROOM_SHARE = {"wide": 0.75, "medium": 0.95, "tight": 1.15, "xtight": 1.2}


def crop_for(frame: str, fc, src_w: int, src_h: int, keep_out=None) -> tuple[int, int, int, int]:
    """The picture's crop for one framing. keep_out: [x0, y0, x1, y1] (shares of the whole picture) around
    something that shouldn't show low in the frame, such as a lit logo: the frame ends above it when it can,
    by closing in a little and lifting. The face always comes first."""
    cx, cy, fh = fc
    room = max(1.0, src_w / W)                      # how far in the source can go and stay sharp
    want = FACE[frame] * src_h / fh if fh else 1.0
    share = ROOM_SHARE[frame]
    if keep_out and frame == "medium":
        share = 1.05                                # the wide closes in to lose it: keep the two clearly apart
    z = max(ZOOM[frame], min(want, room * share))
    cw, ch = int(src_w / z) // 2 * 2, int(src_h / z) // 2 * 2
    if z <= 1.0001:
        return cw, ch, 0, 0
    x = int(np.clip(cx - cw / 2, 0, src_w - cw))
    y = int(np.clip(cy - ch * 0.38, 0, src_h - ch))
    if keep_out and fh:
        kx0, ky0, kx1 = keep_out[0] * src_w, keep_out[1] * src_h, keep_out[2] * src_w
        most = max(z, min(z * 1.3, room * max(ROOM_SHARE.values())))
        for z2 in np.arange(z, most + 1e-6, 0.02):
            w2, h2 = int(src_w / z2) // 2 * 2, int(src_h / z2) // 2 * 2
            x2, y2 = int(np.clip(cx - w2 / 2, 0, src_w - w2)), int(np.clip(cy - h2 * 0.38, 0, src_h - h2))
            if x2 + w2 <= kx0 or x2 >= kx1 or y2 + h2 <= ky0:
                return w2, h2, x2, y2                     # not in this frame
            y3 = int(ky0) - h2
            if y3 >= 0 and cy - y3 <= h2 * 0.45:          # lifted, with the face still in the upper half
                return w2, h2, x2, y3
    return cw, ch, x, y


# ---------- graphics ----------

def _ts(t: float) -> str:
    return captions._ts(t)


from .brand import PITCH_URL, PITCH_RULE

# On-screen graphics sit inside the 5% graphics-safe margin of EBU R 95 (playbook LF-TV-SAFE):
# 96 px in from the sides and 54 px from top/bottom on a 1920x1080 frame. GX is where left-aligned
# cards start: their boxes (outline up to 16 px) then begin at 104 px.
GX = 120
BADGE_PX, BADGE_XY = 118, (100, 60)   # corner badge: size, right and top gap in px


def _fit(text: str, px: int, display: bool = True) -> str:
    """\\fscx/\\fscy tags that keep a left-aligned card line inside the right safe margin ("" if it fits)."""
    k = fit_pct(text, px, W - GX - 96 - 40, display)
    return "" if k >= 100 else rf"\fscx{k}\fscy{k}"


def is_pitch(title: str) -> bool:
    """The Pitch an App segment: any chapter whose name says "pitch an app"."""
    return bool(PITCH_URL) and "pitch an app" in title.lower()


def pitch_ass(plan: dict, start: float, end: float, verdict_at: float | None) -> list[str]:
    """Graphics for the Pitch an App segment, which runs from `start` to `end` in edit time.

    plan["pitch"] (all optional): {"app": "the app's name", "from": "Sarah, Dayton OH",
    "verdict": "BUILD IT", "verdict_sentence": 123}
    """
    p = plan.get("pitch") or {}
    out = []
    mv = r"\move(-900,{y},%d,{y},0,300)\fad(0,300)" % GX
    a, b = start + 0.4, min(end, start + 6.0)
    out.append(f"Dialogue: 2,{_ts(a)},{_ts(b)},PitchK,,0,0,0,,{{{mv.format(y=70)}}}PITCH AN APP")
    app = captions._clean(p.get('app') or 'You pitch it. I build it.')
    out.append(f"Dialogue: 2,{_ts(a + 0.1)},{_ts(b)},ChapT,,0,0,0,,{{{mv.format(y=150)}{_fit(app, 70)}}}{app}")
    out.append(f"Dialogue: 2,{_ts(a + 0.5)},{_ts(b)},Role,,0,0,0,,{{{mv.format(y=250)}}}THE RULE: {PITCH_RULE}")
    if p.get("from") and end - start > 10:
        c, d = b + 0.6, min(end, b + 6.6)
        slide = r"\move(-700,{y},%d,{y},0,260)\fad(0,250)" % GX
        out.append(f"Dialogue: 2,{_ts(c)},{_ts(d)},Role,,0,0,0,,{{{slide.format(y=836)}}}PITCHED BY")
        who = captions._clean(p['from'])
        out.append(f"Dialogue: 2,{_ts(c + 0.1)},{_ts(d)},Name,,0,0,0,,{{{slide.format(y=896)}{_fit(who, 96)}}}{who}")
    if p.get("verdict") and verdict_at is not None and start <= verdict_at < end:
        v, w = verdict_at + 0.2, min(end, verdict_at + 3.6)
        stamp = r"\pos(1660,300)\frz-8\fscx160\fscy160\t(0,140,\fscx100\fscy100)\fad(0,250)"
        out.append(f"Dialogue: 3,{_ts(v)},{_ts(w)},Stamp,,0,0,0,,{{{stamp}}}{captions._clean(p['verdict']).upper()}")
    if end - start > 20:  # the call to pitch, in the last stretch of the segment
        c, d = max(start + 8, end - 9.0), end - 0.4
        out.append(f"Dialogue: 2,{_ts(c)},{_ts(d)},Url,,0,0,0,,{{\\fad(300,300)}}PITCH YOURS IN {PITCH_RULE}  {PITCH_URL}")
    return out


def _label(text: str, n: int = 40) -> str:
    """A graphic's text for the report, cut at a word, not mid-word."""
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "..."


def graphics_boxes(ass_text: str) -> list[dict]:
    """Where each graphic really lands: every Dialogue line is drawn alone by libass, once it has
    slid into place, and its painted box (text, box, outline, shadow) measured. Plus the corner badge.
    [{"style", "text", "box": [x0, y0, x1, y1]}]."""
    head, _, body = ass_text.partition("[Events]")
    fmt, *lines = [ln for ln in body.splitlines() if ln.strip()]
    events = [ln.split(",", 9) for ln in lines if ln.startswith("Dialogue:")]
    boxes = [{"style": "Badge", "text": "badge",
              "box": [W - BADGE_XY[0] - BADGE_PX, BADGE_XY[1], W - BADGE_XY[0], BADGE_XY[1] + BADGE_PX]}]
    if not events:
        return boxes
    slot = 1.5                                    # each line gets its own 1.5 s; measured 0.7 s in
    seq = [f"Dialogue: {e[0].split(':', 1)[1].strip()},{_ts(k * slot)},{_ts(k * slot + slot - 0.1)},"
           + ",".join(e[3:]) for k, e in enumerate(events)]
    with tempfile.TemporaryDirectory() as work:
        f = Path(work) / "one-by-one.ass"
        f.write_text(head + "[Events]\n" + fmt + "\n" + "\n".join(seq) + "\n")
        fps = 10
        cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=0x808080:s={W}x{H}:r={fps}:d={len(seq) * slot}",
               "-vf", f"ass='{_ass_path(f)}':fontsdir='{_ass_path(FONTS_DIR)}',"
                      f"select='eq(mod(n\\,{int(slot * fps)})\\,7)',format=gray",
               "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as pr:
            for e in events:                      # one frame at a time: an episode can have 100+ lines
                buf = pr.stdout.read(W * H)
                if len(buf) < W * H:
                    break
                fr = np.frombuffer(buf, np.uint8)
                ys, xs = np.nonzero((np.abs(fr.astype(np.int16) - 128) > 12).reshape(H, W))
                if len(xs):
                    boxes.append({"style": e[3], "text": _label(re.sub(r"\{[^}]*\}", "", e[9])),
                                  "box": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]})
            err = pr.stderr.read().decode(errors="replace").strip()
        if pr.returncode:
            raise ValueError(err[-200:] or f"ffmpeg exit {pr.returncode}")
    return boxes


NAME_TAG = 5.0         # seconds the host's name stays: read twice, then out of the way of their hands


def name_tag_at(host: str, words: list[dict]) -> tuple[float, float]:
    """When the host's name is on screen: as they say it, when they do near the start, else just after the opening."""
    first = re.sub(r"[^a-z']", "", (host.split() or [""])[0].lower())
    said = next((w["s"] for w in words if w["s"] < 20 and first and re.sub(r"[^a-z']", "", w["w"].lower()) == first), None)
    t0 = 2.5 if said is None else max(0.4, said - 0.1)
    return t0, t0 + NAME_TAG


CARDS_FROM = 300.0      # seconds of talk from which chapters get a card on screen (they're always in the description)


def graphics_ass(plan: dict, words_edit: list[dict], chapters_edit: list[tuple[float, str]],
                 emphasis_edit: list[tuple[float, float]], total: float,
                 verdict_at: float | None = None) -> str:
    cream, black, red = ass_color(CREAM), ass_color(BLACK), ass_color(RED)
    out = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Name,{DISPLAY_FONT},96,{cream},{cream},{black},{black},0,0,0,0,100,100,2,0,3,16,0,7,0,0,0,1
Style: Role,{BODY_FONT},66,{cream},{cream},{red},{red},1,0,0,0,100,100,3,0,3,10,0,7,0,0,0,1
Style: ChapK,{BODY_FONT},40,{cream},{cream},{red},{red},1,0,0,0,100,100,4,0,3,9,0,7,0,0,0,1
Style: ChapT,{DISPLAY_FONT},84,{cream},{cream},{black},{black},0,0,0,0,100,100,1,0,3,14,0,7,0,0,0,1
Style: Bug,{BODY_FONT},26,{cream},{cream},{black},&H96000000,1,0,0,0,100,100,3,0,1,0,2,9,0,40,36,1
Style: Cap,{DISPLAY_FONT},96,{cream},{red},{black},&H64000000,0,0,0,0,100,100,1,0,1,6,3,2,160,160,70,1
Style: PitchK,{DISPLAY_FONT},60,{black},{black},{red},{red},0,0,0,0,100,100,3,0,3,14,0,7,0,0,0,1
Style: Stamp,{DISPLAY_FONT},120,{cream},{cream},{red},{red},0,0,0,0,100,100,2,0,3,22,0,5,0,0,0,1
Style: Url,{BODY_FONT},40,{cream},{cream},{black},{black},1,0,0,0,100,100,4,0,3,12,0,8,0,0,72,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""]
    # corner bug: the show badge is overlaid in the render (brand.badge_overlay), not drawn here
    # host lower third
    slide = r"\move(-420,{y},%d,{y},0,260)\fad(0,250)" % GX
    from .studio import CURRENT as _studio
    host, role = plan.get("host") or _studio.host, plan["host_role"] if "host_role" in plan else _studio.raw.get("host_role") or ""
    t0, t1 = name_tag_at(host, words_edit)
    out.append(f"Dialogue: 2,{_ts(t0)},{_ts(t1)},Name,,0,0,0,,{{{slide.format(y=756)}{_fit(host, 96)}}}{host}")
    if role:
        out.append(f"Dialogue: 2,{_ts(t0 + 0.15)},{_ts(t1)},Role,,0,0,0,,{{{slide.format(y=898)}{_fit(role, 66, False)}}}{role}")
    # chapter cards (skip the first: it opens on the host lower third)
    for i, (t, title) in enumerate(chapters_edit):
        if is_pitch(title):
            end = chapters_edit[i + 1][0] if i + 1 < len(chapters_edit) else total
            out += pitch_ass(plan, t, end, verdict_at)
            continue
        if i == 0 or total < CARDS_FROM:       # a short talk is one conversation: a card every half minute breaks it
            continue
        a, b = t + 0.4, t + 4.6
        mv = r"\move(-700,{y},%d,{y},0,280)\fad(0,300)" % GX
        out.append(f"Dialogue: 2,{_ts(a)},{_ts(b)},ChapK,,0,0,0,,{{{mv.format(y=70)}}}CHAPTER {i + 1}")
        name = captions._clean(title)
        out.append(f"Dialogue: 2,{_ts(a + 0.1)},{_ts(b)},ChapT,,0,0,0,,{{{mv.format(y=144)}{_fit(name, 84)}}}{name}")
    # big captions on the lines that matter
    for es, ee in emphasis_edit:
        rel = [w for w in words_edit if w["s"] >= es - 0.02 and w["e"] <= ee + 0.02]
        pg = captions.pages(rel, max_words=7, max_chars=34)
        if len(pg) > 1 and len(pg[-1]) == 1 and sum(len(w["w"]) + 1 for w in pg[-2] + pg[-1]) <= 34:
            pg[-2:] = [pg[-2] + pg[-1]]                 # never one word alone at the end of a line that matters
        for k, page in enumerate(pg):
            stop = pg[k + 1][0]["s"] if k + 1 < len(pg) else min(total, page[-1]["e"] + 0.45)
            # the whole phrase, still: no word-by-word flashing
            txt = " ".join(captions._clean(y["w"]) for y in page)
            out.append(f"Dialogue: 1,{_ts(page[0]['s'])},{_ts(stop)},Cap,,0,0,0,,{{\\fad(120,120)}}{txt}")
    return flush_left("\n".join(out)) + "\n"


def flush_left(ass: str) -> str:
    """Boxes stacked on the left line up at their edge. A boxed style draws its padding (Outline) outside the words,
    so with every line's words at GX, a thicker box stuck out a few pixels past the one under it."""
    pad = {}
    for ln in ass.split("\n"):
        if ln.startswith("Style:"):
            v = ln[6:].strip().split(",")
            if v[15] == "3" and v[18] == "7":            # an opaque box, placed by its top left
                pad[v[0]] = float(v[16])
    most = max(pad.values(), default=0)

    def fix(ln: str) -> str:
        if not ln.startswith("Dialogue:"):
            return ln
        style = ln.split(",")[3]
        if style not in pad:
            return ln
        return re.sub(r"(\\move\(-?\d+,\d+,)%d," % GX, lambda m: f"{m[1]}{GX - most + pad[style]:g},", ln, count=1)
    return "\n".join(fix(ln) for ln in ass.split("\n"))


def card_ass(kind: str, title: str, length: float, dark: bool = False) -> str:
    """dark: the show's colours turned around, light letters on the dark one, for an episode that ends quietly."""
    cream, black, red = ass_color(CREAM), ass_color(CREAM if dark else BLACK), ass_color(RED)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Small,{BODY_FONT},50,{black},{black},{black},{black},1,0,0,0,100,100,6,0,1,0,0,5,0,0,0,1
Style: Big,{DISPLAY_FONT},300,{black},{black},{black},{black},0,0,0,0,100,100,1,0,1,0,0,5,0,0,0,1
Style: Mid,{DISPLAY_FONT},220,{black},{black},{black},{black},0,0,0,0,100,100,2,0,1,0,0,5,0,0,0,1
Style: Bar,{BODY_FONT},58,{cream},{cream},{red},{red},1,0,0,0,100,100,4,0,3,12,0,5,0,0,0,1
Style: Url,{BODY_FONT},68,{black},{black},{black},{black},1,0,0,0,100,100,3,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    L = []
    if kind == "title":
        if isinstance(title, list) and len(title) == 2:          # two lines given by the plan
            line1 = captions._clean(title[0])
            rest = captions._clean(title[1]).split()
        else:                                # one line, three lines or a plain title: split it in two
            words = captions._clean(" ".join(title) if isinstance(title, list) else title).split()
            cut = len(words) // 2
            line1, rest = " ".join(words[:cut]), words[cut:]
        rest = rest or [""]
        # the words arrive with the card: an empty card, even for a third of a second, reads as a mistake
        line2, last = " ".join(rest[:-1]), rest[-1]   # last word in orange
        L.append(f"Dialogue: 0,{_ts(0.0)},{_ts(length)},Small,,0,0,0,,{{\\pos({W // 2},262)\\fad(120,250)}}{SHOW_NAME}")
        # the two lines at one size, as big as the longer one allows, close enough to read as one title
        k = min(fit_pct(x, 300 * 0.67, W * 0.8) for x in (line1, f"{line2} {last}"))   # 0.67: libass sizes by line height
        grow = f"\\fscx{int(k * .9)}\\fscy{int(k * .9)}\\t(0,300,\\fscx{k}\\fscy{k})"
        half = int(112 * k / 100)
        L.append(f"Dialogue: 0,{_ts(0.0)},{_ts(length)},Big,,0,0,0,,{{\\pos({W // 2},{590 - half})\\fad(100,250){grow}}}{line1}")
        L.append(f"Dialogue: 0,{_ts(0.12)},{_ts(length)},Big,,0,0,0,,{{\\pos({W // 2},{590 + half})\\fad(150,250){grow}}}{line2} {{\\c{red}&}}{last}")
    else:  # outro: lockup in the top half, room below for YouTube's end screen
        n = len(TITLE_LINES)
        step = 136 if n <= 3 else int(408 / n)
        for i, line in enumerate(TITLE_LINES):
            col = f"{{\\c{red}&}}" if i == n - 1 else ""
            k = fit_pct(line, 220, W * 0.9)
            L.append(f"Dialogue: 0,{_ts(0.05 * i)},{_ts(length)},Mid,,0,0,0,,{{\\pos({W // 2},{110 + step * i})\\fad(250,400)\\fscx{k}\\fscy{k}}}{col}{line}")
        y = 110 + step * (n - 1) + 148
        if TAGLINE:
            k = fit_pct(TAGLINE, 58, W * 0.72, False)
            L.append(f"Dialogue: 0,{_ts(0.4)},{_ts(length)},Bar,,0,0,0,,{{\\pos({W // 2},{y})\\fad(250,400)\\fscx{k}\\fscy{k}}}{TAGLINE}")
        # the bottom two lines, big enough for a phone: what to do and where, never the address twice
        low = [f"PITCH ME AN APP IN {PITCH_RULE}", PITCH_URL] if PITCH_URL else ["", SITE_LABEL]
        for k_low, (style, px, line) in enumerate((("Url", 94, low[0]), ("Bar", 80, low[1]))):
            if line:
                k = fit_pct(line, px, W * 0.8, False)
                L.append(f"Dialogue: 0,{_ts(0.8 + 0.4 * k_low)},{_ts(length)},{style},,0,0,0,,"
                         f"{{\\pos({W // 2},{H - 226 + 122 * k_low})\\fad(300,400)\\fscx{k}\\fscy{k}}}{line}")
    return head + "\n".join(L) + "\n"


def pad_music(length: float, fade_in: float = 0.8, fade_out: float = 2.0, vol: float = 0.22) -> np.ndarray:
    """A warm, quiet chord pad (D major add9) for cards."""
    t = np.arange(int(length * SR)) / SR
    x = np.zeros_like(t)
    for f, a in ((73.42, 1.0), (146.83, 0.6), (220.0, 0.45), (293.66, 0.35), (369.99, 0.25), (329.63, 0.2)):
        x += a * (np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.003 * t))
    env = np.minimum(1, t / fade_in) * np.minimum(1, np.maximum(0, (length - t) / fade_out))
    x = x * env * (0.85 + 0.15 * np.sin(2 * np.pi * 0.25 * t))
    return (x / max(1e-6, np.abs(x).max()) * vol).astype(np.float32)


def _loudness(path: Path) -> tuple[float, float]:
    """(integrated LUFS, true peak dBTP) of a finished file, measured the way the platforms measure it."""
    import re
    out = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-vn", "-af", "ebur128=peak=true",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    summ = out[out.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", summ)
    tp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summ)
    return (float(i.group(1)) if i else -70.0, float(tp.group(1)) if tp and tp.group(1) != "-inf" else -70.0)


def master(video: Path, mix: Path, out: Path, lufs: float = -14.0, ceiling: float = -1.0) -> tuple[float, float]:
    """Put the final sound on the picture at -14 LUFS with the true peak under -1 dBTP AFTER AAC encoding.

    A limiter at 4x the sample rate catches the peaks between samples, but AAC encoding can still push a sharp
    transient up by 2 dB (the 2026-12-18 pipeline test: -2.0 dB out of the limiter, 0.0 dBTP in the AAC file,
    on the cold open's first hit). So the file is measured after encoding and, if it's off, made again with
    the gain and the limiter corrected by what was measured (at most 3 tries; the best one is kept)."""
    gain, limit, best = 0.0, 0.79, None
    norm = _final_loudness(mix)   # a measured two-pass loudnorm first, so the first try is usually already right
    for attempt in range(3):
        tmp = out.with_name(f".{out.stem}-master{attempt}{out.suffix}")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(mix), "-map", "0:v", "-map", "1:a",
             "-af", f"{norm}volume={gain:.2f}dB,aresample=192000,alimiter=limit={limit:.4f}:attack=1:release=50:level=false,"
                    "aresample=48000",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-shortest", "-movflags", "+faststart",
             str(tmp)])
        i, tp = _loudness(tmp)
        miss = max(0.0, tp - ceiling + 0.2) * 3 + max(0.0, abs(i - lufs) - 0.5)
        if best is None or miss < best[0]:
            if best:
                best[1].unlink(missing_ok=True)
            best = (miss, tmp, i, tp)
        else:
            tmp.unlink(missing_ok=True)
        if tp <= ceiling - 0.1 and abs(i - lufs) <= 0.5:
            break
        gain += max(-4.0, min(4.0, lufs - i))
        if tp > ceiling - 0.2:
            limit *= 10 ** (-(tp - ceiling + 0.4) / 20)
    best[1].replace(out)
    return best[2], best[3]


RISE = 1.2             # seconds the bright end card takes to come up out of black


def sink_at(length: float, words: list[dict]) -> tuple[float, float]:
    """(start, length) of the fade that takes the last look down to black before the bright end card, badge and all: a
    hard cut there breaks the moment. Up to a second, never over the last word (half a second where the talk runs to
    the very end)."""
    d = min(1.0, max(0.5, length - max((w["e"] for w in words), default=0.0) - 0.2))
    return max(0.0, length - d), d


def shot_job(work: Path, video: Path, at: float, crop: tuple, frame: int, nf: int, graphics: str, inserts: list[dict],
             look: str = "", finish: str = "", badge: bool = True, fade_out: tuple[float, float] | None = None):
    """(file, the job that renders it or None if it's already there) for one finished shot.

    The file's name comes from everything that shapes its picture, so a changed edit never picks up a shot of the
    earlier one, and changing a title or a chapter only renders the shots it's on. `frame` is where the shot starts in
    the edit: the graphics, the inserts and the closing fade are placed on that clock."""
    t0, t1 = frame / FPS, (frame + nf) / FPS
    head, events = graphics.split("[Events]\n", 1)

    def on_screen(line: str) -> bool:
        a, b = (sum(float(x) * u for x, u in zip(ts.split(":"), (3600, 60, 1))) for ts in line.split(",", 3)[1:3])
        return a < t1 and b > t0

    now = [ln for ln in events.splitlines() if not ln.startswith("Dialogue:") or on_screen(ln)]
    on = [ins for ins in inserts if ins["s"] < t1 and ins["e"] > t0]
    fades = fade_out is not None and fade_out[0] < t1
    if t0 > 2 and not on and not fades and not any(ln.startswith("Dialogue:") for ln in now):
        frame, t0 = 2 * FPS, 2.0      # only the badge, already faded in: the same picture wherever the cut puts it
    cw, ch, x, y = crop
    chain = (f"[0:v]{look}fps={FPS}:start_time=0,crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos{finish},setsar=1,"
             f"setpts=(N+{frame})/{FPS}/TB,ass='@ASS@':fontsdir='{_ass_path(FONTS_DIR)}'[g]")
    files, last = [], "g"
    if badge:
        files += ["-loop", "1", "-itsoffset", f"{max(0.0, t0 - 1):.4f}", "-i", str(BADGE)]
        chain += ";" + badge_overlay("g", "1:v", "b", BADGE_PX, f"W-w-{BADGE_XY[0]}", str(BADGE_XY[1]), 1.0)
        last = "b"
    for k, ins in enumerate(on):              # on top: a full-screen insert covers the name bar and the badge
        skip = max(0.0, t0 - ins["s"] - 0.5)
        files += ["-ss", f"{skip:.4f}", "-itsoffset", f"{ins['s'] + skip:.4f}", "-i", str(ins["file"])]
        chain += (f";[{last}][{k + 1 + badge}:v]overlay=eof_action=pass:enable='between(t,{ins['s']:.4f},"
                  f"{ins['e'] - 0.001:.4f})'[o{k}]")
        last = f"o{k}"
    chain += f";[{last}]" + (f"fade=t=out:st={fade_out[0]:.3f}:d={fade_out[1]:.3f}," if fades else "") + "setpts=PTS-STARTPTS[v]"
    ass = head + "[Events]\n" + "\n".join(now) + "\n"
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.4f}", "-i", str(video), *files, "-filter_complex", chain,
           "-map", "[v]", "-frames:v", str(nf), "-an", *finished_encode_args()]
    out = work / f"shot-{shot_name([*cmd, ass], video, BADGE, *(ins['file'] for ins in on))}.mp4"

    def make() -> None:
        words = out.with_suffix(".ass")
        words.write_text(ass)
        part = out.with_name(out.stem + ".part.mp4")                # a stopped run never leaves half a shot behind
        run([*(c.replace("@ASS@", _ass_path(words)) for c in cmd), str(part)])
        part.replace(out)
        words.unlink()
    return out, None if out.exists() else make


def render_card(kind: str, title, length: float, work: Path, sound: np.ndarray | None = None,
                dark: bool = False) -> Path:
    ass = work / f"{kind}.ass"
    ass.write_text(card_ass(kind, title, length, dark))
    music = work / f"{kind}.wav"
    write_wav(music, pad_music(length) if sound is None else sound)
    out = work / f"{kind}.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={ffmpeg_color(BLACK if dark else CREAM)}:s={W}x{H}:r={FPS}",
         "-i", str(music), "-t", f"{length:.3f}",
         "-vf", f"ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'" + (f",fade=t=in:d={RISE}" if kind == "outro" else ""),
         *finished_encode_args(),
         "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2", str(out)])
    return out


# ---------- outputs ----------

SUB_LINE = 42          # characters a subtitle line holds (the broadcast and streaming norm)
SUB_MAX = 6.0          # seconds one subtitle may stay


HUSH_AFTER = 0.9       # seconds of silence after a key line before the music returns


def hush_end(end: float, words: list[dict]) -> float:
    """When the music comes back after a key line: soon, unless they hold the pause. Then it waits with them and
    returns as they speak again (coming back halfway through a silence, it sounds like a slip)."""
    nxt = min((w["s"] for w in words if w["s"] > end + 0.05), default=None)
    if nxt is None or nxt - end < 1.5:
        return end + HUSH_AFTER
    return max(end + HUSH_AFTER, nxt - 0.1)


def heard_words(words: list[dict], pieces: list[dict], to_edit) -> list[dict]:
    """The words still heard after the edit, on its clock. A cut may trim the edge of a word ("And" run together
    with the line before): it counts while most of it is there, or the subtitles miss a word people hear."""
    from .shorts import close_sentences
    out = []
    for n, w in enumerate(words):
        for p in pieces:
            a, b = max(w["s"], p["s"]), min(w["e"], p["e"])
            if b - a >= 0.5 * max(0.01, w["e"] - w["s"]):
                out.append({**w, "n": n, "s": to_edit(a), "e": to_edit(b)})
                break
    return close_sentences(out, words)                    # half a sentence left out never runs on into the next


SMALL_LAST = {"it", "that", "this", "them", "so", "too", "there", "though", "yet", "now"}   # a last word that gives nothing away


def sub_cues(words: list[dict]) -> list[list[dict]]:
    """The words as subtitles: up to two lines each, broken where the phrases break, never one word left over.
    Every way of cutting them is weighed at once, so a good break is never bought with a bad one next to it."""
    from .shorts import _page_break
    n = len(words)
    best: list[tuple[float, int]] = [(0.0, 0)] + [(1e9, 0)] * n
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            c = words[i:j]
            chars = len(" ".join(w["w"] for w in c))
            d = c[-1]["e"] - c[0]["s"]
            if len(c) > 1 and (chars > 2 * SUB_LINE - 4 or d > SUB_MAX):
                break
            cost = 1.0
            tail = i > 0 and len(c) == 1 and re.sub(r"[^a-z]", "", c[0]["w"].lower()) in SMALL_LAST \
                and not re.search(r"[.?!]$", words[i - 1]["w"])
            for a, b in zip(c, c[1:]):
                # words after a real pause wait for it; a small last one ("believe ... it.") has nothing to hold back
                small = b is c[-1] and re.sub(r"[^a-z.?!]", "", b["w"].lower()).rstrip(".?!") in SMALL_LAST and b["w"][-1:] in ".?!"
                cost += 0 if small else 6 * max(0.0, b["s"] - a["e"] - 0.9)
                if re.search(r"[.?!]$", a["w"]):
                    # two whole short sentences may share one; the tail of one never runs into the next
                    cost += 1.2 if i == 0 or re.search(r"[.?!]$", words[i - 1]["w"]) else 6.0
            shown = (words[j]["s"] if j < n else c[-1]["e"] + 1.0) - c[0]["s"]
            cost += 3 * max(0.0, 1.0 - shown) + 0.25 * max(0.0, chars / max(shown, 0.1) - 17)      # time to read it
            held = i > 0 and not tail and c[0]["s"] - words[i - 1]["e"] > 0.9               # one word after a held pause lands alone
            if len(c) == 1 and not (re.search(r"[.?!]$", c[0]["w"])
                                    and (i == 0 or held or re.search(r"[.?!]$", words[i - 1]["w"]))):
                cost += 4                                                # one word alone, unless it's all they said
            if j < n:
                cost += 1.5 * _page_break(words[j - 1], words[j], words[j + 1] if j + 1 < n else None)
            if best[i][0] + cost < best[j][0]:
                best[j] = (best[i][0] + cost, i)
    out, j = [], n
    while j:
        out.append(words[best[j][1]:j])
        j = best[j][1]
    return out[::-1]


def sub_text(cue: list[dict]) -> str:
    """One subtitle's words, on two balanced lines when they don't fit on one."""
    from .shorts import _page_break
    text = " ".join(w["w"] for w in cue)
    if len(text) <= SUB_LINE:
        return text

    def bad(k: int) -> float:
        a, b = (" ".join(w["w"] for w in x) for x in (cue[:k], cue[k:]))
        return 50 * max(0, max(len(a), len(b)) - SUB_LINE) + abs(len(a) - len(b)) / 10 + 2 * _page_break(cue[k - 1], cue[k], cue[k + 1] if k + 1 < len(cue) else None)
    if len(cue) < 2:
        return text
    k = min(range(1, len(cue)), key=bad)
    return " ".join(w["w"] for w in cue[:k]) + "\n" + " ".join(w["w"] for w in cue[k:])


def srt(words_edit: list[dict], path: Path, offset: float, opening: list[dict] | None = None) -> None:
    """The episode's subtitles. opening: the cold open's words on its own clock, which starts the episode."""
    def ts(t):
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    main = [{**w, "s": w["s"] + offset, "e": w["e"] + offset} for w in words_edit]
    # each line of the opening comes from its own place in the talk: two of them never share a subtitle
    cues = []
    for _, line in groupby(sorted(opening or [], key=lambda w: w["s"]), key=lambda w: w.get("bite", 0)):
        line = list(line)
        line[-1] = {**line[-1], "w": re.sub(r"[,;:]$", ".", line[-1]["w"])}
        cues += sub_cues(line)
    cues += sub_cues(main)
    lines = []
    for i, c in enumerate(cues):
        # up long enough to read, and gone before the next one starts
        end = max(c[-1]["e"] + 0.3, c[0]["s"] + 1.0)
        if i + 1 < len(cues):
            end = min(end, cues[i + 1][0]["s"] - 0.04)
        lines += [str(i + 1), f"{ts(c[0]['s'])} --> {ts(max(end, c[0]['s'] + 0.1))}", sub_text(c), ""]
    path.write_text("\n".join(lines))


def fcpxml(path: Path, original: str, orig_fps_num: int, orig_fps_den: int, orig_w: int, orig_h: int,
           shots: list[dict], hook: Path, title: Path, outro: Path, hook_len: float, title_len: float,
           outro_len: float, chapters_edit: list[tuple[float, str]], name: str, mac_dir: str,
           inserts: list[dict] | None = None, angle2: tuple | None = None, mic: tuple | None = None) -> None:
    from urllib.parse import quote
    from xml.sax.saxutils import quoteattr

    def f30(t):
        return f"{round(t * FPS) * 100}/3000s"

    fd = f"{orig_fps_den}/{orig_fps_num}s"

    def src_t(t):  # on the original camera's frame grid
        n = round(t * orig_fps_num / orig_fps_den)
        return f"{n * orig_fps_den}/{orig_fps_num}s"

    def url(p):
        return "file://" + quote(p)

    main_len = sum(s["e"] - s["s"] for s in shots)
    total = hook_len + title_len + main_len + outro_len
    res = [f'<format id="r1" name="FFVideoFormat1080p30" frameDuration="100/3000s" width="1920" height="1080" colorSpace="1-1-1 (Rec. 709)"/>',
           f'<format id="r2" name="FFVideoFormatRateUndefined" frameDuration="{fd}" width="{orig_w}" height="{orig_h}" colorSpace="1-1-1 (Rec. 709)"/>',
           f'<asset id="a1" name="Camera" start="0s" duration="{src_t(10_000)}" hasVideo="1" format="r2" videoSources="1" hasAudio="1" audioSources="1" audioChannels="1" audioRate="44100">'
           f'<media-rep kind="original-media" src={quoteattr(url(original))}/></asset>']
    if angle2:   # the side phone: its picture rides on lane 1 over camera A, whose sound stays on the spine
        res.append(f'<asset id="a5" name="Camera B" start="0s" duration="{src_t(10_000)}" hasVideo="1" format="r2" videoSources="1" hasAudio="1" audioSources="1" audioChannels="1" audioRate="44100">'
                   f'<media-rep kind="original-media" src={quoteattr(url(angle2[0]))}/></asset>')
    if mic:      # the MV7+ track from Take One: the episode's real sound, under every camera shot
        res.append(f'<asset id="a6" name="Mic" start="0s" duration="{src_t(10_000)}" hasAudio="1" audioSources="1" '
                   f'audioChannels="1" audioRate="48000"><media-rep kind="original-media" src={quoteattr(url(mic[0]))}/></asset>')
    for aid, p, ln in (("a2", hook, hook_len), ("a3", title, title_len), ("a4", outro, outro_len)):
        if ln <= 0:
            continue
        res.append(f'<asset id="{aid}" name={quoteattr(p.stem)} start="0s" duration="{f30(ln)}" hasVideo="1" format="r1" videoSources="1" hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000">'
                   f'<media-rep kind="original-media" src={quoteattr(url(mac_dir + "/" + p.name))}/></asset>')
    inserts = inserts or []
    for k, ins in enumerate(inserts):
        res.append(f'<asset id="s{k + 1}" name={quoteattr(ins["file"].stem)} start="0s" duration="{f30(ins["e"] - ins["s"])}" '
                   f'hasVideo="1" format="r1" videoSources="1">'
                   f'<media-rep kind="original-media" src={quoteattr(url(mac_dir + "/" + ins.get("dir", "screen") + "/" + ins["file"].name))}/></asset>')
    spine, pos = [], 0.0
    if hook_len > 0:
        spine.append(f'<asset-clip ref="a2" offset="0s" name="Cold open" start="0s" duration="{f30(hook_len)}" format="r1"/>')
    pos += hook_len
    if title_len > 0:
        spine.append(f'<asset-clip ref="a3" offset="{f30(pos)}" name="Title" start="0s" duration="{f30(title_len)}" format="r1"/>')
    pos += title_len
    main0 = pos
    ch = list(chapters_edit)
    for sh in shots:
        d = sh["e"] - sh["s"]
        cw, chh, x, y = sh["crop"]
        scale = sh["src_w"] / cw                  # the zoom this shot really uses (it follows the face size)
        # position in FCP's units: percent of frame height, from centre
        px = -((x + cw / 2) - sh["src_w"] / 2) / sh["src_h"] * 100 * scale
        py = ((y + chh / 2) - sh["src_h"] / 2) / sh["src_h"] * 100 * scale
        marks = ""
        while ch and ch[0][0] < (pos - main0) + d - 0.01:
            ct, cn = ch.pop(0)
            marks += f'<chapter-marker start="{src_t(sh["s"] + max(0, ct - (pos - main0)))}" duration="{fd}" value={quoteattr(cn)}/>'
        edit0 = pos - main0
        conn = ""
        for k, ins in enumerate(inserts):   # screen cut-ins ride on the lane above, starting inside this shot
            if edit0 - 1e-4 <= ins["s"] < edit0 + d - 1e-4:
                kind = "Journey" if ins.get("kind") == "journey" else "Screen"
                conn += (f'<asset-clip ref="s{k + 1}" lane="{(2 if kind == "Journey" else 1) + (1 if angle2 else 0)}" offset="{src_t(sh["s"] + ins["s"] - edit0)}" '
                         f'name={quoteattr(kind + ": " + ins["label"])} start="0s" duration="{f30(ins["e"] - ins["s"])}" format="r1"/>')
                if kind == "Journey":   # a marker on his line, so every step is easy to find in Final Cut
                    marks += (f'<marker start="{src_t(sh["s"] + ins["s"] - edit0)}" duration="{fd}" '
                              f'value={quoteattr("Step " + str(ins["step"]["n"]) + ": " + ins["label"])}/>')
        adj = (f'<adjust-transform position="{px:.2f} {py:.2f}" scale="{scale:.3f} {scale:.3f}"/>' if scale != 1 else "")
        if sh.get("cam") == "b" and angle2:
            adj_b, adj = adj, ""                    # the crop belongs to camera B's picture, not to the one under it
            conn = (f'<asset-clip ref="a5" lane="1" offset="{src_t(sh["s"])}" name="Camera B" start="{src_t(sh["s"] + angle2[1])}" '
                    f'duration="{f30(d)}" format="r2" tcFormat="NDF">{adj_b}<adjust-volume amount="-96dB"/></asset-clip>') + conn
        if mic and sh["s"] + mic[1] >= 0:
            adj += '<adjust-volume amount="-96dB"/>'          # the phone's own sound off; the mic plays
            conn = (f'<asset-clip ref="a6" lane="-1" offset="{src_t(sh["s"])}" name="Mic" start="{src_t(sh["s"] + mic[1])}" '
                    f'duration="{f30(d)}" audioRole="dialogue"/>') + conn
        spine.append(f'<asset-clip ref="a1" offset="{f30(pos)}" name="Camera" start="{src_t(sh["s"])}" duration="{f30(d)}" format="r2" tcFormat="NDF">{adj}{conn}{marks}</asset-clip>')
        pos += d
    if outro_len > 0:
        spine.append(f'<asset-clip ref="a4" offset="{f30(pos)}" name="Outro" start="0s" duration="{f30(outro_len)}" format="r1"/>')
    pos += outro_len
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
  <resources>
    {chr(10).join('    ' + r for r in res)}
  </resources>
  <library>
    <event name={quoteattr(name)}>
      <project name={quoteattr(name + " - episode edit")}>
        <sequence format="r1" duration="{f30(pos)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">
          <spine>
            {chr(10).join('            ' + s for s in spine)}
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>
"""
    path.write_text(xml)


def fmt_chapter(t: float) -> str:
    t = int(t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"



def _final_loudness(wav: Path, target: str = "I=-14:TP=-1.5:LRA=11") -> str:
    """A measured (two-pass, linear) loudnorm for the finished mix, as a filter prefix; '' if it can't measure."""
    import re
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(wav), "-af",
                        f"loudnorm={target}:print_format=json", "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        return ""
    j = json.loads(m.group(0))
    return (f"loudnorm={target}:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}"
            f":measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true,aresample={SR},")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.episode")
    ap.add_argument("video", help="the camera video (any size; 16:9)")
    ap.add_argument("--clips", required=True, help="the clip engine's output folder (transcript.json, hook-cold-open.mp4)")
    ap.add_argument("--plan", required=True, help="episode.json: title, host, drop_sentences, chapters, emphasis, pitch")
    ap.add_argument("--audio", help="sound source if not the video's own")
    ap.add_argument("--angle2", help="second camera (side phone); default: the one the clip engine used")
    ap.add_argument("--angle2-original", help="path of the second camera's original file on the Mac, for the timeline")
    ap.add_argument("--one-camera", action="store_true", help="ignore a second camera")
    ap.add_argument("--no-open", action="store_true",
                    help="no cold open and no title card (a later part, e.g. Episode 1's part B; see clipengine.join)")
    ap.add_argument("--no-outro", action="store_true", help="no outro card (a first part that another part follows)")
    ap.add_argument("--original", help="path of the original camera file on the Mac, for the Final Cut timeline")
    ap.add_argument("--original-fps", help="the original's frame rate, e.g. 30/1 (default: read from it, or the video)")
    ap.add_argument("--original-size", help="the original's size, e.g. 3840x2160 (default: read from it, or the video)")
    ap.add_argument("--reuse-main", action="store_true", help="no longer needed: an unchanged picture is found and used again by itself")
    ap.add_argument("--closing-bed", type=int, default=1,
                    help="chapter number (1-based) from which a quiet score plays under the talk into the outro; -1 = last")
    ap.add_argument("--mac-dir", help="folder on the Mac where these files will live (for the timeline)")
    ap.add_argument("--screen", action="append", default=[],
                    help="screen recording, Take One take folder or folder of them to cut to (default: the "
                         "episode's Screen folder, or episode.json's screen.sources)")
    ap.add_argument("--cues", help="cue-markers.json from the filming viewer (default: found next to the "
                    "video or in the episode's Raw folder; used for chapters when episode.json has none)")
    ap.add_argument("--no-screen", action="store_true", help="no screen-recording cut-ins")
    ap.add_argument("--journey", help="the episode's journey pack (journey.json); default: episode.json's "
                    "\"journey\", or a Journey folder next to Clips")
    ap.add_argument("--no-journey", action="store_true", help="no journey-pack inserts")
    ap.add_argument("--model", default=__import__("os").environ.get("CLIPENGINE_MODEL", "small.en"),
                    help="speech model for the screen recordings' narration")
    args = ap.parse_args(argv)

    clips = Path(args.clips)
    work = clips / ".work" / "episode"
    work.mkdir(parents=True, exist_ok=True)
    plan = json.loads(Path(args.plan).read_text())
    tr = json.loads((clips / "transcript.json").read_text())
    words, sents = tr["words"], tr["sentences"]
    src = probe(Path(args.video))
    audio, a_path, a_off, mic_ok = voice_track(Path(args.video), clips, work, args.audio)

    words = real_edges(words, audio)
    if not args.no_open and not (clips / "hook-cold-open.mp4").exists():     # before the long render, not after it
        raise SystemExit(f"Episode not made: the cold open isn't in {clips} (hook-cold-open.mp4). "
                         "Make it first with clipengine.coldopen, or pass --no-open.")
    from .plancheck import joined_halves, unreasoned
    bare = unreasoned(plan, sents)
    if bare:
        raise SystemExit("Episode not made: " + bare[0])
    halves = joined_halves(plan, sents, words)
    if halves:
        raise SystemExit("Episode not made. The plan puts words in the speaker's mouth:\n  - " + "\n  - ".join(halves))
    pieces = plan_edit(words, sents, set(plan.get("drop_sentences", [])), audio, src.duration, src,
                       plan.get("hold") or (), clips / ".work" / "faces",
                       end_rest=min(6.0, max(0.2, float(plan.get("end_hold") or 1.8))),
                       unhurried=plan.get("unhurried") or ())
    from .shorts import lost_voice, stretches
    a8 = audio[:len(audio) // 6 * 6].reshape(-1, 6).mean(axis=1).astype(np.float32)
    lost = lost_voice([(p["s"], p["e"]) for p in pieces], words,
                      stretches(plan.get("drop_sentences"), {s["id"]: s for s in sents}), a8, 0.0)
    for x in lost:
        print(f"   ! {'clear voice' if x['word'] else 'a sound (probably not a word)'} was cut out near \"{x['near']}\" ({x['at']:.1f} s)")
    by_id = {s["id"]: s for s in sents}
    emph_src = [(by_id[i]["s"], by_id[i]["e"]) for i in plan.get("emphasis", []) if i in by_id]
    shots = plan_shots(pieces, words, close_through(plan.get("emphasis") or [], plan.get("hold") or (), by_id, words))
    kept = sum(p["e"] - p["s"] for p in pieces)
    print(f"edit: {len(pieces)} pieces, {len(shots)} shots, {kept / 60:.1f} min kept of {src.duration / 60:.1f}")

    # source time -> edit time
    def to_edit(t: float) -> float | None:
        acc = 0.0
        for p in pieces:
            if p["s"] - 0.001 <= t <= p["e"] + 0.001:
                return acc + (t - p["s"])
            if t < p["s"]:
                return acc
            acc += p["e"] - p["s"]
        return None

    words_edit = heard_words(words, pieces, to_edit)
    if not plan.get("chapters") or args.cues:              # the filming viewer's beat log, if he used it
        info = cues.apply(plan, Path(args.video), clips, sents, work, Path(args.cues) if args.cues else None)
        if info:
            print(f"cues: clap at {info['clap']}s, {len(info.get('chapters', []))} chapters, {len(info['marks'])} marks")
    if not plan.get("chapters"):
        plan["chapters"] = [[sents[0]["id"], plan.get("title", "Episode")]]
    elif by_id.get(plan["chapters"][0][0], sents[0])["s"] - sents[0]["s"] > 30:
        # the first named beat comes well in: the talk before it gets its own chapter, not the beat's name
        plan["chapters"] = [[sents[0]["id"], "Intro"]] + plan["chapters"]
    chapters_edit = [(to_edit(by_id[i]["s"]) or 0.0, name) for i, name in plan["chapters"]]
    chapters_edit[0] = (0.0, chapters_edit[0][1])
    emph_edit = [(to_edit(a), to_edit(b)) for a, b in emph_src if to_edit(a) is not None and to_edit(b) is not None]

    # second camera: line it up by sound, then cut to it on the "medium" shots
    b_src, b_off = None, None
    a2 = None if args.one_camera else (Path(args.angle2) if args.angle2 else find_angle2(Path(args.video), clips))
    if a2 and a2.exists():
        b_off, conf = find_offset(Path(args.video), a2, work)
        if conf >= 4:
            b_src = probe(a2)
            b_src.look = color_match(Path(args.video), a2, b_off)
        else:
            print(f"angle 2: weak sound match ({conf:.1f}) with {a2.name}; using one camera")
            b_off = None
    # said to the viewer: the plan's "lens" lines, and the line that leads up to each key line
    said = list(plan.get("lens") or []) + [i - k for i in plan.get("emphasis") or [] for k in (0, 1)]
    side_on = bool(b_src) and is_profile(b_src)
    # "room" lines: camera B's whole picture, when the host is showing the place
    room = stretches(plan.get("room"), by_id)
    # the host turned and spoke to camera B: that's the camera to be on (a plan's "lens" line still wins)
    to_b = []
    if b_src:
        try:
            from .shorts import talks_to_b
            mine = stretches(plan.get("lens"), by_id)
            to_b = [(s, e) for s, e in talks_to_b(src, 0.0, b_src, -b_off, [(sh["s"], sh["e"]) for sh in shots],
                                                  clips / ".work" / "faces")
                    if not any(min(e, y) - max(s, x) > 0.5 * (e - s) for x, y in mine)]
            for s, e in to_b:
                print(f"  the host talks to camera B at {s:.0f}-{e:.0f} s of the recording: shown from there")
        except Exception as e:                       # only a better choice of camera: never a reason to stop
            print(f"  (which camera the host talks to wasn't measured: {e})")
    nb = assign_cameras(shots, b_off, b_src.duration if b_src else 0.0, B_SIDE if side_on else B_STAY,
                        stretches(said, by_id), stretches(plan.get("side"), by_id) + room + to_b)
    if b_src:
        print(f"angle 2: {a2.name} lined up at {b_off:+.3f}s; {nb} of {len(shots)} shots use it"
              + (" (it sees the host from the side, so its turns are short)" if side_on else ""))

    # framing from the face position
    faces = clips / ".work" / "faces"
    samples = whole_track(src.path, src.duration, 0.5, faces)
    b_samples = whole_track(b_src.path, b_src.duration, 0.25, faces) if b_src else []
    for sh in shots:
        if sh["cam"] == "b":
            # the side camera is framed like the main one: off the empty desk and the floor, on the host
            fb = face_center(b_samples, sh["s"] + b_off, sh["e"] + b_off, b_src.width, b_src.height)
            shows = sum(max(0.0, min(sh["e"], y) - max(sh["s"], x)) for x, y in room) > 0.5 * (sh["e"] - sh["s"])
            sh["room"] = shows
            sh["crop"] = (b_src.width // 2 * 2, b_src.height // 2 * 2, 0, 0) if shows else \
                crop_for("medium", fb, b_src.width, b_src.height)
            sh["src_w"], sh["src_h"] = b_src.width, b_src.height
            continue
        fc = face_center(samples, sh["s"], sh["e"], src.width, src.height)
        sh["crop"] = crop_for(sh["frame"], fc, src.width, src.height, plan.get("keep_out"))
        sh["src_w"], sh["src_h"] = src.width, src.height

    # screen recordings: cut to the build whenever he talks about it
    inserts = []
    if not args.no_screen:
        idxs, names = broll.load_sources(args.screen, Path(args.video), clips, plan, args.model)
        if idxs:
            inserts = broll.plan_inserts(plan, idxs, names, sents, words, set(plan.get("drop_sentences", [])),
                                         to_edit, clips)
            sdir = clips / "screen"
            sdir.mkdir(exist_ok=True)
            broll.render_all(inserts, idxs, sdir, work)
            for ins in inserts:
                ins["dir"] = "screen"

    # journey pack: the remade screens, questions and decisions of how the build happened,
    # each landing on the line where he talks about that step
    jins = []
    pack_path = None if args.no_journey else (Path(args.journey) if args.journey else
                                               journey.find_pack(Path(args.video), clips, plan))
    if pack_path and pack_path.exists():
        pack = journey.load_pack(pack_path)
        jins = journey.plan_inserts(pack, sents, set(plan.get("drop_sentences", [])), to_edit, clips,
                                    busy=[(i["s"], i["e"]) for i in inserts])
        journey.render_all(jins, clips / "journey")
    inserts = sorted(inserts + jins, key=lambda i: i["s"])

    # audio, piece by piece with 6 ms crossfades at every cut
    fade = int(0.006 * SR)
    chunks = []
    for sh in shots:
        a, n = int(round(sh["s"] * SR)), int(round(round((sh["e"] - sh["s"]) * FPS) / FPS * SR))
        seg = audio[a:a + n].copy()
        if len(seg) < n:
            seg = np.pad(seg, (0, n - len(seg)))
        if sh["jump"]:
            seg[:fade] *= np.linspace(0, 1, fade)
        chunks.append(seg)
    for k in range(len(chunks) - 1):
        if shots[k + 1]["jump"]:
            chunks[k][-fade:] *= np.linspace(1, 0, fade)
    voice = soften_s(np.concatenate(chunks), SR, CEILING - 2)      # the polish after this lifts the hiss about 2 dB
    main_len = len(voice) / SR
    voice_wav = work / "main_voice.wav"
    write_wav(voice_wav, voice)

    gfx = work / "graphics.ass"
    vs = (plan.get("pitch") or {}).get("verdict_sentence")
    verdict_at = to_edit(by_id[vs]["s"]) if vs in by_id else None
    gfx.write_text(graphics_ass(plan, words_edit, chapters_edit, emph_edit, main_len, verdict_at))
    try:
        gfx_boxes = graphics_boxes(gfx.read_text())
    except (subprocess.CalledProcessError, ValueError) as e:     # a check, never a reason to stop
        print(f"  (graphics safe-area check skipped: {e})")
        gfx_boxes = None
    # the picture, shot by shot: camera, graphics, badge and inserts in one go, encoded once
    vparts, jobs, frame = [], [], 0
    finish = show_grade(Path(args.video), clips) if b_src else ""
    fade_out = None if args.no_outro else sink_at(main_len, words_edit)
    for sh in shots:
        nf = round((sh["e"] - sh["s"]) * FPS)
        cam, at = (b_src, sh["s"] + b_off) if sh.get("cam") == "b" else (src, sh["s"])
        look = b_src.look if sh.get("cam") == "b" and b_src.look else ""
        look = look and (room_look(look) if sh.get("room") else look) + ","
        p, job = shot_job(work, cam.path, at, sh["crop"], frame, nf, gfx.read_text(), inserts, look, finish,
                          badge=not sh.get("room"), fade_out=fade_out)
        if job and p not in vparts:
            jobs.append(job)
        vparts.append(p)
        frame += nf
    print(f"  shots: {len(jobs)} to make, {len(shots) - len(jobs)} already made", flush=True)
    together(jobs)
    for old in work.glob("shot*.*"):                                # shots from an edit that's gone
        if old.with_suffix(".mp4") not in vparts:
            old.unlink()

    # their sound goes under them; the picture isn't touched again
    main_final = work / "main_final.mp4"
    main_v = work / "main_video.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(main_v), "-i", str(voice_wav), "-map", "0:v", "-map", "1:a",
           "-af", f"volume={talk_gain(voice, SR):.1f}dB,{VOICE_POLISH},{LEVELLER},"
           "loudnorm=I=-14:TP=-1.2:LRA=9,aformat=channel_layouts=stereo,aresample=48000",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR)]
    # used again only when it would come out exactly the same: same shots, in the same order, and the same sound
    same = shot_name([*cmd, *(p.name for p in vparts), hashlib.sha1(voice_wav.read_bytes()).hexdigest()])
    stamp = work / "main_final.txt"
    if main_final.exists() and stamp.exists() and stamp.read_text() == same:
        print("  picture unchanged: using the one already made")
    else:
        stamp.unlink(missing_ok=True)
        concat(vparts, main_v)
        run([*cmd, str(main_final)])
        stamp.write_text(same)

    hook = clips / "hook-cold-open.mp4"
    hook_len = 0.0 if args.no_open else probe(hook).duration
    co_meta = clips / "coldopen-made.json"   # the cold open's report (coldopen.json is the plan)
    if not co_meta.exists() or "lines" not in co_meta.read_text():
        co_meta = clips / "coldopen.json"
    hook_has_title = args.no_open or (co_meta.exists() and json.loads(co_meta.read_text()).get("title_card", False))
    title_len, outro_len = 3.4, 0.0 if args.no_outro else (12.0 if sum(s["e"] - s["s"] for s in shots) >= CARDS_FROM else 8.0)
    from . import coldopen as co
    # title card: a soft chord that carries on from the cold open's sting
    t_bed = co.render_score(co.bed_score(title_len + 0.5), work, "title_bed", title_len)
    title_card = render_card("title", plan.get("title_lines") or plan["title"], title_len, work,
                             (t_bed.mean(axis=1) / max(1e-6, np.sqrt(np.mean(t_bed ** 2))) * 10 ** (-19 / 20)))
    card_len = outro_len or 8.0
    outro = render_card("outro", plan["title"], card_len, work, np.zeros(int(card_len * SR), np.float32),
                        dark=plan.get("end_card") == "dark")

    # picture: the finished parts end to end
    episode = clips / "episode.mp4"
    joined = work / "episode_video.mp4"
    if hook_has_title:                     # the cold open already lands on the title: no second card
        title_len = 0.0
    seq = ([] if args.no_open else [hook]) + ([] if hook_has_title else [title_card]) + [main_final] \
        + ([] if args.no_outro else [outro])
    lengths = dict(zip(seq, join_finished(seq, joined, work)))

    # sound: the parts' own audio, plus a score under the closing words that swells into the outro
    def pcm(p: Path) -> np.ndarray:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vn", "-ac", "2", "-ar", str(SR),
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, np.int16).astype(np.float32).reshape(-1, 2) / 32768
        n = int(round(lengths[p] * SR))              # exactly as long as its picture
        return np.pad(x, ((0, max(0, n - len(x))), (0, 0)))[:n]
    none = np.zeros((0, 2), np.float32)
    parts_a = [none if args.no_open else pcm(hook), pcm(title_card) if not hook_has_title else none,
               pcm(main_final), none if args.no_outro else pcm(outro)]
    audio_all = np.concatenate(parts_a)
    main_at = len(parts_a[0]) + len(parts_a[1])
    main_end = main_at + len(parts_a[2])
    ch_i = args.closing_bed if args.closing_bed > 0 else len(chapters_edit)
    bed_from = main_at + int(chapters_edit[ch_i - 1][0] * SR) if ch_i > 1 else main_at
    bed_len = (len(audio_all) - bed_from) / SR
    last_word = max(w["e"] for w in words_edit)
    swell = (main_at - bed_from) / SR + last_word + 0.3
    at0 = (main_at - bed_from) / SR                                        # the talk's start on the music's clock
    starts = [c for c, _ in chapters_edit] + [last_word + 0.3]
    moods = plan.get("chapter_moods") or []
    sections = [(max(0.0, at0 + a), at0 + b, str(moods[i]) if i < len(moods) else "tender")
                for i, (a, b) in enumerate(zip(starts, starts[1:])) if at0 + b > 1.0 and b - a > 1.0]
    breaths = [(at0 + w["e"], x["s"] - w["e"]) for w, x in zip(words_edit, words_edit[1:]) if x["s"] - w["e"] >= 0.7]
    bed = co.render_score(co.episode_score(bed_len, sections, breaths, None if args.no_outro else swell),
                          work, "closing_bed", bed_len)
    bed = co.level(bed, -3.0 + co.episode_curve(len(bed), sections, swell))        # the build, then the level set below
    bed = bed / max(1e-6, np.sqrt(np.mean(bed ** 2)))
    t = np.arange(len(bed)) / SR
    voice = np.abs(audio_all[bed_from:bed_from + len(bed)].mean(axis=1))
    k = int(0.2 * SR)
    venv = movavg(voice, k)
    level = np.where(t < (main_end - bed_from) / SR, 10 ** (-27 / 20), 10 ** (-16 / 20))  # under talk / outro
    for qc in plan.get("quiet_chapters", []):                             # let the hardest part sit in silence
        a0 = (main_at - bed_from) / SR + chapters_edit[qc - 1][0]
        b0 = (main_at - bed_from) / SR + (chapters_edit[qc][0] if qc < len(chapters_edit) else main_len)
        level[(t >= a0) & (t < b0)] = 0
    sm = int(1.5 * SR)
    level = movavg(level, sm)
    level *= np.minimum(1, t / 4.0)                                       # fade in
    # the key line is said into silence, and the music comes back after it: every key line but the last (the last
    # one carries the ending), or the plan's "hush" lines
    hush = [(to_edit(by_id[i]["s"]), to_edit(by_id[i]["e"])) for i in plan.get("hush", (plan.get("emphasis") or [])[:-1])
            if i in by_id]
    still = np.ones(len(bed), np.float32)
    for a, b in hush:
        if a is not None and b is not None:
            still[(t >= at0 + a - 0.5) & (t < at0 + hush_end(b, words_edit))] = 0
    level *= movavg(still, int(0.8 * SR))
    from .shorts import held_silence
    still = np.ones(len(bed), np.float32)
    lines = [(to_edit(by_id[i]["s"]), to_edit(by_id[i]["e"])) for i in plan.get("hold") or () if i in by_id]
    for a, b in held_silence(words_edit, [x for x in lines if None not in x]):
        still[(t >= at0 + a) & (t < at0 + b)] = 0
    level *= movavg(still, int(0.3 * SR))
    level *= 1 - 0.35 * np.clip(venv / 0.04, 0, 1)                        # duck under speech
    speech_to_music = playbook.speech_to_music_db(audio_all[bed_from:bed_from + len(bed)].mean(axis=1),
                                                  bed.mean(axis=1) * level, venv,
                                                  talk_end=int((main_end - bed_from)))
    audio_all[bed_from:bed_from + len(bed)] += bed * level[:, None]
    audio_all /= max(1.0, np.abs(audio_all).max() / 0.97)
    mix = work / "episode_audio.wav"
    write_wav(mix, audio_all.reshape(-1), channels=2)
    master(joined, mix, episode)

    offset = hook_len + title_len
    opening = [] if args.no_open or not co_meta.exists() else json.loads(co_meta.read_text()).get("words") or []
    if hook_len and not opening:
        print("  ! the cold open has no subtitles: it was made before its words were saved. Make it again to add them")
    srt(words_edit, clips / "episode.srt", offset, opening)
    # LF-CHAPTERS: YouTube shows no chapters at all if one breaks its rules (0:00 first, 3+, 10 s+ each)
    yt_ch, ch_notes = playbook.fix_chapters(([] if args.no_open else [(0.0, str(plan.get("opening_chapter") or "Intro"))])
                                            + [(t + offset, n) for t, n in chapters_edit])
    for n in ch_notes:
        print(f"chapters: {n}")
    ch_lines = [f"{fmt_chapter(t)} {n}" for t, n in yt_ch]
    (clips / "episode-chapters.txt").write_text("\n".join(ch_lines) + "\n")
    meta = {"length": round(probe(episode).duration, 2), "main_length": round(main_len, 2), "pieces": len(pieces),
            "shots": len(shots), "kept_minutes": round(kept / 60, 2), "chapters": ch_lines,
            "offset": offset,
            "screen_cut_ins": [{"at_episode": fmt_chapter(i["s"] + offset), "length": round(i["e"] - i["s"], 1),
                                "label": i["label"], "sentence": i["sentence"], **i["render"]}
                               for i in inserts if i.get("kind") != "journey"],
            "journey_steps": [{"at_episode": fmt_chapter(i["s"] + offset), "length": round(i["e"] - i["s"], 1),
                               "step": i["step"]["n"], "label": i["label"], "sentence": i["sentence"]}
                              for i in inserts if i.get("kind") == "journey"]}
    # what the study of top podcasts would flag (never blocks; see clipengine/playbook.py, clips/knowledge/)
    holds, held = [], 0.0
    for i, sh in enumerate(shots):
        held += sh["e"] - sh["s"]
        if i + 1 == len(shots) or shots[i + 1].get("cam") != sh.get("cam"):
            holds.append(round(held, 2))
            held = 0.0
    meta["lost_voice"] = lost
    from . import quality
    quality.readme_episode(clips, lost)
    meta.update({"speech_to_music_db": speech_to_music, "title": plan["title"], "hook_length": round(hook_len, 2), "two_cameras": bool(b_src),
                 "shot_lengths": [round(sh["e"] - sh["s"], 2) for sh in shots], "angle_holds": holds,
                 "frame": [W, H], "graphics_boxes": gfx_boxes})
    pb = playbook.check_episode(meta, plan["title"], playbook._cold_open_text(clips))
    meta["playbook"] = [{"level": lvl, "rule": rid, "note": msg} for lvl, rid, msg in pb]
    print(playbook.report(pb))
    # what was made (not the plan: Claude often keeps the plan, episode.json, in this same folder)
    (clips / "episode-made.json").write_text(json.dumps(meta, indent=1))
    # the Final Cut timeline: always made. On the Mac the video IS the original; from the cloud, pass
    # --original with the Mac path (and its fps/size if that file isn't here to read)
    original = args.original or str(Path(args.video).resolve())
    if True:
        here = Path(original) if Path(original).exists() else Path(args.video)
        o = probe(here)
        fr = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                  "-of", "csv=p=0", str(here)]).stdout.strip() or "30/1"
        num, den = (int(x) for x in (args.original_fps or fr).split("/"))
        ow, oh = (int(x) for x in (args.original_size or f"{o.width}x{o.height}").split("x"))
        # move title/outro cards next to the episode so the timeline can find them
        for p in (title_card, outro):
            (clips / f"episode-{p.name}").write_bytes(p.read_bytes())
        fcpxml(clips / f"{plan['title']} - Final Cut episode.fcpxml", original, num, den, ow, oh, shots,
               hook, clips / "episode-title.mp4", clips / "episode-outro.mp4", hook_len, title_len, outro_len,
               chapters_edit, plan["title"], args.mac_dir or str(clips), inserts,
               (args.angle2_original or str(b_src.path), b_off, b_src.width, b_src.height) if b_src else None,
               (str(a_path.resolve()), a_off) if mic_ok else None)
    if not (args.no_open or args.no_outro):   # a part goes out through clipengine.join instead
        deliver(clips, plan["title"])
    print(json.dumps(meta, indent=1))
    return 0


def deliver(clips: Path, title: str) -> Path | None:
    """Put the finished episode where the host looks for it: <Episode>/Episode/ (next to Raw and Clips)."""
    root = next((d for d in [clips, *clips.resolve().parents][:4] if (d / "Raw").is_dir()), None)
    if root is None:
        return None
    out = root / "Episode"
    out.mkdir(exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "", title).strip() or "Episode"
    import shutil
    for src, name in ((clips / "episode.mp4", f"{safe}.mp4"), (clips / "episode.srt", f"{safe}.srt"),
                      (clips / "episode-chapters.txt", "episode-chapters.txt"),
                      (clips / f"{title} - Final Cut episode.fcpxml", f"{safe} - Final Cut episode.fcpxml")):
        if src.exists():
            shutil.copy2(src, out / name)
    print(f"episode: copied to {out}")
    return out


if __name__ == "__main__":
    raise SystemExit(main())
