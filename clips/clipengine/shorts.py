"""Vertical shorts in the show's "human" style (the host, 2026-12-10).

The rule: keep it the host and the show's ethos (human, real; less preacher, more cool stuff),
at the standard of the best short-form creators for this kind of show. What that means here,
learned from tonight's research and his notes on the first trailer test ("too many close-ups
and weird angles", "no gizmos and gadgets", "keep it human, not AI looking"):

  * One steady, chest-up frame with his whole cap in it, like a person behind a camera.
    No zoom change on every cut. A very slow push (about 3-4 % over a thought) keeps it alive;
    a held, tighter frame only on the one or two lines that matter (plan "emphasis").
  * Jump cuts remove dead air, but a beat is kept after a finished sentence so it breathes.
  * Captions are calm: a whole phrase at a time on one or two lines, clean white sans with a dark edge, one
    key word in the brand accent, a quick fade. No bounce, no per-word flashing.
  * No title card on top of his face: the first spoken line is the hook.
  * IT STANDS ALONE (the host, 2026-12-23: "it feels like every one, there's a bigger story going on"): one
    whole story in the order it was told, set-up, turn and landing, with the asides taken out (plan "story"). One
    plain line at the top left says where we are for the first seconds (plan "context"), then it's gone.
    Lines from different stories are never joined, and order never changes: that read like a non sequitur.
  * ONE LAYER OF WRITING: the captions. The context line is far from them and short-lived; the plan's "hook" is
    the post's title and the cover's words, never a headline over the picture.
  * The full show badge sits steady in the top-right corner from the first frame (inside the
    apps' safe area, below their top icons).
  * Sound: phone-mic cleanup (rumble, hiss, harsh "s"), gentle compression, -14 LUFS.
  * A light, natural grade: a little contrast and warmth, nothing stylised.

Round 2 (2026-12-10, after studying Diary of a CEO, Lex Fridman, MrBeast and the three closest short-form
creators to the host: Wes Huff, Riley Brown, Jefferson Fisher):
  * (retired 2026-12-18: a hook headline box over the captions)
  * MUSIC WITH A POINT (score.py): real recorded piano and strings, written to the story. Something new enters on
    every "turn", it lets go under the "key" line, and the full harmony lands right after. ~9 dB under the voice
    ("2/3 the video, 1/3 music"). Plan keys: "mood": "lift" (default) | "tension" | "tender";
    "music_db" (+/- nudge); "music": "none" to drop it.
  * THE LAST WORD LANDS: the picture holds after it (on the last frame if they talk straight on) while the music rings out.
  * "look": phone (calms a busy wall behind him) or studio (3300K basement); "voice": phone or mv7; hum notches.
  * Two cameras: camera B comes in on a new thought only, never for the first, emphasis or last line.

Plan fields used from a moments.json clip: start, end, title, hook (post title and cover words), drop_sentences, emphasis
(sentence ids for the held tighter frame), keywords (words to colour), launch (end tag),
broll ([{"at": sentence id or seconds, "video": path, "dur": s}]), look, voice, music, calm_wall.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .brand import DISPLAY_FONT, SHOW_NAME, LAUNCH_KICKER, BADGE, CREAM, BLACK, RED, FONTS_DIR, ass_color
from .media import VideoInfo, concat_line, run
from .reframe import track
from .score import story_music
from .transcribe import FILLERS

FPS = 30
W, H = 1080, 1920

# pacing
MAX_GAP = 0.42          # pauses longer than this are cut
LEAD, TAIL = 0.07, 0.16  # kept around words at a cut
SENTENCE_TAIL = 0.34    # kept after a finished sentence (a breath after a strong line)
MIN_PIECE = 0.35
MIN_PAGE = 0.5         # a caption page stays at least this long (else it's joined to a neighbour)

# framing (zoom 1.0 = the full height of a 16:9 source)
BASE_ZOOM = 1.0
PUSH = 0.035            # slow push over a long shot
EMPH_ZOOM = 1.14        # held tighter frame for an emphasis line
HEADROOM = 0.055        # space above the top of his cap, as a share of the frame height

# layout (1080x1920). Safe area: top ~200 px and bottom ~480 px are covered by app UI.
BADGE_SIZE = 150
BADGE_X, BADGE_Y = W - BADGE_SIZE - 56, 214
CAP_Y = 1335
COVER_Y = 1210

# ---------------------------------------------------------------- cutting

def _sentence_end(word: str) -> bool:
    return bool(re.search(r"[.?!]$", word))


def segments(words: list[dict], start: float, end: float, drop: set[int] | None = None,
             sentences: list[dict] | None = None, max_gap: float = MAX_GAP,
             end_hold: float = 0.0) -> list[tuple[float, float]]:
    """Source ranges to keep: pauses over max_gap and dropped sentences are cut out,
    with a breath kept after finished sentences."""
    dropped = [(x["s"] - 0.01, x["e"] + 0.01) for x in sentences or [] if drop and x["id"] in drop]
    # a word belongs to the piece when its middle is inside it (word times are rough at the edges);
    # the cut itself never starts more than 0.05 s before the piece, so a filler before it stays out
    keep = [w for w in words if start <= (w["s"] + w["e"]) / 2 <= end
            and not any(a <= (w["s"] + w["e"]) / 2 <= b for a, b in dropped)]
    if not keep:
        return [(start, end)]
    runs, cur = [], [keep[0]]
    for a, b in zip(keep, keep[1:]):
        if b["s"] - a["e"] > max_gap or any(a["e"] <= (x + y) / 2 <= b["s"] for x, y in dropped):
            runs.append(cur)
            cur = []
        cur.append(b)
    runs.append(cur)
    segs = []
    for i, r in enumerate(runs):
        tail = SENTENCE_TAIL if _sentence_end(r[-1]["w"]) else TAIL
        if i + 1 < len(runs):
            nxt = runs[i + 1][0]["s"] - LEAD
        else:   # the last line: hold on them for a beat (their reaction), never into their next words
            tail = max(tail, end_hold)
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


def _cached_track(path: Path, lo: float, hi: float, cdir: Path, words: list[dict] | None = None):
    """Face samples, cached next to the work files: re-editing a short doesn't re-scan the video."""
    key = cdir.parent / "faces" / f"{path.name}-{lo:.2f}-{hi:.2f}.json"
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


def window(samples, t0: float, t1: float, vid: VideoInfo, zoom: float, base_cx: float,
           headroom: float = HEADROOM) -> dict:
    """Crop window in source pixels: centred on his face, cap fully in frame with headroom."""
    ch = vid.height / zoom
    cw = ch * 9 / 16
    if cw > vid.width:
        cw = vid.width / zoom
        ch = cw * 16 / 9
    cw, ch = int(cw) // 2 * 2, int(min(ch, vid.height)) // 2 * 2
    cx, cy, fh = _face_stats(samples, t0, t1)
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
    im = im.filter(ImageFilter.GaussianBlur(max(24, u * 0.16)))
    im.save(out)
    return out


# how much the wall behind him is calmed (phone footage in a busy room; the studio needs none)
WALL_SAT, WALL_DIM = 0.5, 0.86


def render_shot(vid: VideoInfo, src_t: float, n_frames: int, win: dict, z1: float, out: Path,
                grade: str, calm_wall: bool = False) -> None:
    """One shot: crop the window, then a slow eased push (zoom 1 -> z1, anchored at the top of
    his cap and the middle of his face so nothing ever gets cut), scaled to 1080x1920."""
    n = max(1, n_frames)
    if z1 <= 1.0005:
        zexpr = "1"
    else:
        zexpr = f"1+{z1 - 1:.5f}*(on/{n})"   # linear push: steady, like a slider
    px, py = win["px"], win["py"]
    # zoompan moves in whole input pixels: give it ~1.6x the output size so a slow push is smooth
    k = max(1.0, 1.6 * W / win["w"])
    up_w, up_h = int(win["w"] * k) // 2 * 2, int(win["h"] * k) // 2 * 2
    crop = f"fps={FPS},crop={win['w']}:{win['h']}:{win['x']:.0f}:{win['y']:.0f}"
    zoom = (f"scale={up_w}:{up_h}:flags=bicubic,"
            f"zoompan=z='{zexpr}':x='{px:.4f}*(iw-iw/zoom)':y='{py:.4f}*(ih-ih/zoom)':d=1:s={W}x{H}:fps={FPS},setsar=1")
    color, sharpen = grade.lstrip(",").split(",unsharp", 1)
    inputs = ["-ss", f"{max(0, src_t):.3f}", "-i", str(vid.path)]
    # colour work happens on whichever is smaller, the source or the output: same look, half the time on 720p
    first = win["w"] < W
    size = f"{win['w']}:{win['h']}" if first else f"{W}:{H}"
    if calm_wall:
        inputs += ["-loop", "1", "-i", str(person_mask(win, out.with_suffix(".mask.png"), z1))]
        color = (f"{color},format=gbrp,split[fg0][bg0];"
                 f"[bg0]hue=s={WALL_SAT},colorchannelmixer=rr={WALL_DIM}:gg={WALL_DIM}:bb={WALL_DIM}[bg];"
                 f"[1:v]format=gray,scale={size}[m];[fg0]format=gbrap[fga0];[fga0][m]alphamerge[fg];"
                 "[bg][fg]overlay=format=auto:shortest=1,format=yuv420p")
    steps = [crop, color, zoom] if first else [crop, zoom, color]
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
         f"[0:v]{','.join(steps)},unsharp{sharpen},format=yuv420p[v]", "-map", "[v]",
         "-frames:v", str(n), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
         "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)])


GRADE = (",eq=contrast=1.05:saturation=1.04:gamma=0.99,"
         "colorbalance=rs=0.015:gs=0.005:bs=-0.02:rm=0.01:bm=-0.01,"
         "unsharp=5:5:0.35:5:5:0")

# The studio (basement, every light 3300K, cameras white-balanced to 3300K, black curtain, orange wash,
# the neon): footage arrives neutral and clean. Keep blacks deep but not crushed, a little contrast,
# skin slightly warm, orange left alone (the brand colour must stay #FF4F00-ish), a whisper of grain
# so the phone's smoothing doesn't read plastic.
STUDIO_GRADE = (",eq=contrast=1.06:saturation=1.02:gamma=0.98,"
                "colorbalance=rs=0.01:gs=0.0:bs=-0.012:rh=0.005:bh=-0.008,"
                "curves=all='0/0.02 0.5/0.49 1/0.98',"
                "unsharp=5:5:0.25:5:5:0,noise=alls=3:allf=t")

# look -> (grade, calm the wall)
LOOKS = {"phone": (GRADE, True), "studio": (STUDIO_GRADE, False), "plain": (GRADE, False)}


# ---------------------------------------------------------------- captions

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


CAP_SIZE = 78           # what the best shorts use: a whole phrase, comfortably readable (BBC's floor is 75 px)
CAP_CHARS = 38          # a page: up to about eight words on one or two lines
CONTEXT_SIZE = 46
CONTEXT_X, CONTEXT_Y = 74, 224      # top left, level with the badge: far from the captions, clear of the face
CONTEXT_CHARS = 26      # a line of it stops short of the badge
CONTEXT_TIME = (3.5, 6.0)


def _clean(w: str) -> str:
    w = w.replace("{", "(").replace("}", ")").replace("\\", "/")
    return re.sub(r"[,;:]+$", "", w)


# widest one-line caption page: centred, it must stay clear of the apps' like/comment/share column on the
# right (SH-SAFE-ZONES, 162 px), so 1080 - 2 x 162 = 756. Wider pages go on two lines. (Was 880, which ran
# under the buttons on YouTube Shorts and TikTok.)
CAP_MAX_PX = 1080 - 2 * 162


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
    if re.search(r"[,.;:!?]$", ws[i - 1]) or nxt in _BREAK_BEFORE:
        cost -= 4
    return cost


def _balance(ws: list[str]) -> int:
    """Where to break a page into two lines: about the same width, at a natural break in the phrase."""
    return min(range(1, len(ws)), key=lambda i: _break_cost(ws, i)) if len(ws) > 1 else 1


def phrases(words: list[dict], max_words: int = 8, max_chars: int = CAP_CHARS, min_page: float = 0.0
            ) -> list[list[dict]]:
    """Caption pages that follow how he talks: a whole phrase at a time, on one or two lines. They break on
    punctuation and pauses; when a run is too long, where he breathes (the biggest gap), never after a weak word."""
    ws = [w for w in words if re.sub(r"[^a-z']", "", w["w"].lower()) not in FILLERS]
    ws = [w for w, nxt in zip(ws, ws[1:] + [None]) if nxt is None or w["w"].lower() != nxt["w"].lower()]   # "this this"
    runs, cur = [], []
    for i, w in enumerate(ws):
        cur.append(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        if re.search(r"[.?!,;:]$", w["w"]) or nxt is None or nxt["s"] - w["e"] > 0.28 or nxt.get("cut"):
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)

    def fits(p):
        ws = [x["w"] for x in p]
        if len(ws) > max_words or len(" ".join(ws)) > max_chars:
            return False
        k = _balance(ws)
        return _cap_px(" ".join(ws)) <= CAP_MAX_PX or (
            len(ws) > 1 and max(_cap_px(" ".join(ws[:k])), _cap_px(" ".join(ws[k:]))) <= CAP_MAX_PX)

    def split(run):
        """The run in as few pages as it takes, broken where it reads best."""
        best: list[tuple[float, int]] = [(0.0, 0)]
        for end in range(1, len(run) + 1):
            options = []
            for start in range(max(0, end - max_words), end):
                page = run[start:end]
                if not fits(page) and len(page) > 1:
                    continue
                cost = best[start][0] + 3.0 + (2.0 if len(page) <= 2 else 0.0)
                if end < len(run):
                    a, b = run[end - 1], run[end]
                    bare = re.sub(r"[^a-z']", "", a["w"].lower())
                    cost -= min(max(0.0, b["s"] - a["e"]), 0.25) * 8
                    cost += 3.0 if bare in WEAK or bare in _HANG else 0.0
                    # a name or a count stays in one piece: "Tiger Woods", "17 year old"
                    named = a["w"][:1].isupper() and b["w"][:1].isupper() and a["w"] != "I"
                    cost += 3.0 if named or a["w"][:1].isdigit() else 0.0
                    if re.sub(r"[^a-z']", "", b["w"].lower()) in _BREAK_BEFORE:
                        cost -= 1.0
                options.append((cost, start))
            best.append(min(options))
        pages, end = [], len(run)
        while end:
            start = best[end][1]
            pages.insert(0, run[start:end])
            end = start
        return pages

    out = []
    for r in runs:
        out += split(r)
    # a one- or two-word page next to a close neighbour reads choppy: join them when it still fits
    merged = []
    for p in out:
        if merged:
            prev = merged[-1]
            both = prev + p
            gap = p[0]["s"] - prev[-1]["e"]
            short = len(prev) <= 2 or len(p) <= 2
            if short and gap < 0.6 and not p[0].get("cut") and not re.search(r"[.?!]$", prev[-1]["w"]) and fits(both):
                merged[-1] = both
                continue
        merged.append(p)
    # a page on screen for under min_page (fast talk, tight jump cuts) can't be read: join it to the
    # next page, or the one before, when the result still fits on one line
    min_page = max(min_page, MIN_PAGE)

    def shown(i, pages):
        end = pages[i + 1][0]["s"] if i + 1 < len(pages) else pages[i][-1]["e"] + 0.45
        return min(end, pages[i][-1]["e"] + 0.45) - pages[i][0]["s"]

    def joinable(p, q):
        if re.search(r"[.?!]$", p[-1]["w"]) and len(p) > 1 and not (len(q) == 1 and re.search(r"[.?!]$", q[0]["w"])):
            return False                     # never run two sentences into one page
        return not q[0].get("cut") and fits(p + q)

    changed = True
    while changed:
        changed = False
        for i in range(len(merged)):
            n = len(merged[i])
            d = shown(i, merged)
            if d >= (min_page if n > 1 else min_page * 0.7) and n / max(0.01, d) <= 6.0:
                continue
            if i + 1 < len(merged) and joinable(merged[i], merged[i + 1]) \
                    and merged[i + 1][0]["s"] - merged[i][-1]["e"] < 0.6:
                merged[i:i + 2] = [merged[i] + merged[i + 1]]
            elif i > 0 and joinable(merged[i - 1], merged[i]) and merged[i][0]["s"] - merged[i - 1][-1]["e"] < 0.6:
                merged[i - 1:i + 1] = [merged[i - 1] + merged[i]]
            else:
                continue
            changed = True
            break
    return merged


def _key_index(page: list[dict], keywords: set[str]) -> int | None:
    best, score = None, 0.0
    for i, w in enumerate(page):
        bare = re.sub(r"[^a-z0-9$']", "", w["w"].lower())
        if not bare or bare in STOP:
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
    """A line wider than max_chars comes in two balanced lines."""
    text = text.replace(r"\N", " ")
    ws = text.split()
    if len(text) <= max_chars or len(ws) < 2:
        return text
    k = _balance(ws)
    return " ".join(ws[:k]) + r"\N" + " ".join(ws[k:])


def _bright(color: str) -> str:
    """The brand accent, lightened until it reads clearly inside the captions' dark edge."""
    rgb = [int(color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def light(c):
        return sum(k * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4)
                   for k, x in zip((0.2126, 0.7152, 0.0722), c))
    while light(rgb) < 0.265:
        rgb = [x + (1 - x) * 0.08 for x in rgb]
    return "#" + "".join(f"{round(x * 255):02X}" for x in rgb)


def caption_ass(words: list[dict], length: float, keywords: list[str] | None = None,
                launch: bool = False, last_word_end: float | None = None, context: str | None = None,
                max_chars: int = CAP_CHARS, min_page: float = 0.0) -> str:
    cream, black, red = ass_color(CREAM), ass_color(BLACK), ass_color(_bright(RED))
    kw = {k.lower().strip("$") for k in (keywords or [])}
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter,{CAP_SIZE},&H00FFFFFF,&H00FFFFFF,&H00141414,&H80000000,-1,0,0,0,100,100,0,0,1,6,1.5,5,80,80,0,1
Style: Context,Inter,{CONTEXT_SIZE},{black},{black},{cream},{cream},-1,0,0,0,100,100,0,0,3,18,0,7,60,60,0,1
Style: Tag,Inter,40,{black},{black},{cream},{cream},-1,0,0,0,100,100,1.5,0,3,16,0,5,60,60,0,1
Style: TagName,{DISPLAY_FONT},84,{cream},{cream},{black},{black},0,0,0,0,100,100,1.5,0,3,16,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [head]
    pg = phrases(words, max_chars=max_chars, min_page=min_page)
    tag_at = min(length - 0.9, (last_word_end or length) + 0.05) if launch and length > 6 else length
    for k, page in enumerate(pg):
        s = max(0.0, page[0]["s"] - 0.05)
        nxt = pg[k + 1][0]["s"] - 0.05 if k + 1 < len(pg) else length
        e = min(length, nxt, page[-1]["e"] + (0.45 if k + 1 < len(pg) else 1.2), tag_at)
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
        if len(page) > 1 and _cap_px(text) > CAP_MAX_PX:
            k = _balance([w["w"] for w in page])
            txt = txt[:k - 1] + [txt[k - 1] + r"\N" + txt[k]] + txt[k + 1:]
        fade = r"\fad(70,0)" if s > 0.1 else ""      # the first words are there on the very first frame
        lines.append(f"Dialogue: 0,{_ts(s if s > 0.1 else 0)},{_ts(e)},Cap,,0,0,0,,{{\\pos({W // 2},{CAP_Y}){fade}}}" + " ".join(txt))
    if context:
        # one plain line that tells a stranger where they are ("Day 224 of posting a video every day"), up while
        # his first sentence lands, then gone. It never repeats the captions and never sits near them.
        first_end = next((w["e"] for w in words if _sentence_end(w["w"])), CONTEXT_TIME[0])
        until = min(length, max(CONTEXT_TIME[0], min(CONTEXT_TIME[1], first_end + 0.3)))
        text = _two_lines(_clean(context), CONTEXT_CHARS)
        lines.append(f"Dialogue: 3,{_ts(0)},{_ts(until)},Context,,0,0,0,,"
                     f"{{\\pos({CONTEXT_X},{CONTEXT_Y})\\fad(0,250)}}{text}")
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
              "deesser=i=0.35:m=0.5:f=0.5,"
              "acompressor=threshold=-21dB:ratio=2.6:attack=12:release=140:makeup=1.5"),
    "mv7": ("highpass=f=70,lowpass=f=16000,"
            "afftdn=nr=5:nf=-50:tn=1,"
            "equalizer=f=140:t=q:w=1.0:g=1.0,equalizer=f=350:t=q:w=1.4:g=-1.5,equalizer=f=4500:t=q:w=1.2:g=1.5,"
            "deesser=i=0.3:m=0.5:f=0.5,"
            "acompressor=threshold=-20dB:ratio=3:attack=8:release=120:makeup=1.5"),
}
LOUD = "loudnorm=I=-14:TP=-1.5:LRA=8"
VOICE_CHAIN = VOICE_CHAINS["phone"] + "," + LOUD


def hum_notches(audio: Path, t0: float, t1: float, room_tone: tuple[float, float] | None = None) -> str:
    """Steady hum (a furnace, a fridge, mains buzz) shows up as narrow peaks in the quietest moments.
    Find them (40-1000 Hz) in the room tone, or else in the quietest second of this range, and notch them.
    Returns ffmpeg filters ('' when the room is clean)."""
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
Dialogue: 0,0:00:00.00,0:00:05.00,Cover,,0,0,0,,{{\\an5\\pos({W // 2},{COVER_Y})}}{text}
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


def choose_angles(shots: list[dict], two_cam: bool) -> list[int]:
    """Camera A (eye level, he talks to you) is home. Camera B (30-45 degrees) comes in for a new thought
    after he has held A for a while, and never for the opening line, an emphasis line or the last line:
    those are said to the viewer, so they belong on the lens he is looking into. B never runs long."""
    if not two_cam:
        return [0] * len(shots)
    out, on_a, on_b = [], 0.0, 0.0
    for i, sh in enumerate(shots):
        d = sh["e"] - sh["s"]
        first, last = i == 0, i == len(shots) - 1
        cur = out[-1] if out else 0
        if first or last or sh["emph"]:
            pick = 0
        elif cur == 0 and on_a >= 3.0 and d >= 2.0:
            pick = 1
        elif cur == 1 and (on_b >= 4.5 or d > 7.0):
            pick = 0
        else:
            pick = cur
        if pick == 0:
            on_a, on_b = (on_a + d if cur == 0 else d), 0.0
        else:
            on_b, on_a = (on_b + d if cur == 1 else d), 0.0
        out.append(pick)
    return out


MUSIC_GAP = 9.0    # dB the music sits under the voice while they talk (big podcast shorts measured 6-10)
END_BEAT = 0.8     # seconds kept after the last word, so it lands instead of being cut off
RING_OUT = 1.9     # the same, when music rings out under it


def end_beat(segs: list[tuple[float, float]], words: list[dict], ring: float
             ) -> tuple[list[tuple[float, float]], float]:
    """Let the last word land. The picture runs on until he starts his next word (never cutting the last one
    short), and whatever is still missing of `ring` seconds after it is held on his last frame while the music
    rings out. Returns (segs, seconds to hold)."""
    s0, e0 = segs[-1]
    said = [w for w in words if s0 <= (w["s"] + w["e"]) / 2 <= e0]
    if not said:
        return segs, 0.0
    last = max(w["e"] for w in said)
    e0 = min(max(e0, last + 0.04), last + ring)
    return segs[:-1] + [(s0, e0)], round(max(0.0, last + ring - e0), 3)


def settle(segs: list[tuple[float, float]], words: list[dict], audio: Path, audio_offset: float
           ) -> list[tuple[float, float]]:
    """Where a cut lands between two words said in one breath, move it to the quietest instant between them:
    word times are rough, and a cut 50 ms early turns "Championship" into "Champion"."""
    def quiet(t: float, before: float, after: float) -> float:
        a = max(0.0, t - before + audio_offset)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{before + after:.3f}", "-i", str(audio),
                              "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, np.float32)
        if len(x) < 640:
            return t
        level = np.convolve(x * x, np.ones(320) / 320, "valid")
        return a - audio_offset + (int(np.argmin(level)) + 160) / 16000

    out = []
    for k, (a, b) in enumerate(segs):
        inside = [w for w in words if a <= (w["s"] + w["e"]) / 2 <= b]
        if inside:
            first, last = inside[0], inside[-1]
            # a word is in by its middle: the cut never moves far enough to let its neighbour in
            mid = lambda w: (w["s"] + w["e"]) / 2
            floor = max((mid(w) for w in words if w["s"] < first["s"]), default=-1.0) + 0.01
            ceiling = min((mid(w) for w in words if w["s"] > last["s"]), default=1e9) - 0.01
            if any(0 <= first["s"] - w["e"] < 0.1 for w in words if w["s"] < first["s"]):
                a = max(floor, quiet(first["s"], 0.10, 0.04))
            if k + 1 < len(segs) and any(-0.02 <= w["s"] - last["e"] < 0.1 for w in words if w["s"] > last["s"]):
                b = min(ceiling, quiet(last["e"], 0.03, 0.14))
        if out and a < out[-1][1]:
            a = out[-1][1]
        out.append((a, max(b, a + 0.1)))
    return out


def hold_still(shot: Path, seconds: float, out: Path) -> int:
    """The last frame of the last shot, held for the end beat with a slow push so it never looks stuck.
    Returns the number of frames made."""
    still, n = out.with_suffix(".png"), max(1, round(seconds * FPS))
    run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.2", "-i", str(shot), "-update", "1", str(still)])
    run(["ffmpeg", "-y", "-v", "error", "-i", str(still), "-vf",
         f"scale={W * 3}:-2:flags=bicubic,zoompan=z='1+0.012*on/{n}':x='iw/2-iw/zoom/2':y='ih/3-ih/zoom/3':"
         f"d={n}:s={W}x{H}:fps={FPS},setsar=1,format=yuv420p", "-frames:v", str(n),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)])
    return n


def music_bed(length: float, voice_wav: Path, cdir: Path, turns: list[float], key: tuple[float, float],
              end_at: float, mood: str = "lift", db: float = 0.0) -> dict:
    """The music under a short, written to its story (score.py) and set under his voice: it dips under his
    words, leaves room where consonants live, and sits MUSIC_GAP dB below him (measured, not guessed).
    db: the plan's nudge (+ louder, - quieter)."""
    from .episode import write_wav
    raw, out = cdir / "music-raw.wav", cdir / "music.wav"
    write_wav(raw, story_music(length, turns, key, end_at, mood), channels=2)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-i", str(voice_wav), "-filter_complex",
         "[0:a]aresample=48000,aformat=channel_layouts=stereo,equalizer=f=2400:t=q:w=0.8:g=-4[m];"
         "[1:a]aformat=channel_layouts=stereo[k];"
         "[m][k]sidechaincompress=threshold=0.1:ratio=2:attack=40:release=500:makeup=1[o]",
         "-map", "[o]", "-t", f"{length:.3f}", str(out)])
    gap = MUSIC_GAP - db
    v, m = _integrated(voice_wav, end_at), _integrated(out, end_at)
    if v is None or m is None or m <= -70:
        raise RuntimeError("the music came out silent")
    return {"file": out, "gain_db": round(v - gap - m, 2), "gap_db": gap, "mood": mood}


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
    segs = []
    for k, (a, b) in enumerate(pieces):
        hold = clip.get("end_hold", 1.0) if k == len(pieces) - 1 else 0.0
        segs += segments(words, a, b, set(clip.get("drop_sentences") or []), sentences,
                         float(clip.get("max_gap") or MAX_GAP), end_hold=hold)
    has_music = (clip.get("music") or "bed") != "none"
    segs = settle(segs, words, audio, audio_offset)
    segs, held = end_beat(segs, words, float(clip.get("end_beat") or (RING_OUT if has_music else END_BEAT)))
    start, end = pieces[0][0], pieces[-1][1]
    emph = [(sents[i]["s"], sents[i]["e"]) for i in clip.get("emphasis") or [] if i in sents]
    shots = shots_for(segs, emph)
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
    angles = choose_angles(shots, two_cam)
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
            spans: list[list[float]] = []              # only the stretches this short uses, not what's between them
            for a, b in sorted(mine):
                if spans and a - spans[-1][1] < 4.0:
                    spans[-1][1] = b
                else:
                    spans.append([a, b])
            for a, b in spans:
                lo, hi = max(off, a - 0.5), min(off + v.duration, b + 0.5)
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
        angles = choose_angles(shots, two_cam)
        log(f"    several people on camera A: framing follows who's talking ({len(shots)} shots)")

    parts, remap, pos, jobs = [], [], 0.0, []
    for i, sh in enumerate(shots):
        fa, fb = round(sh["s"] * FPS), round(sh["e"] * FPS)
        nf = fb - fa
        if nf < 2:
            continue
        z0 = float(clip.get("emph_zoom") or EMPH_ZOOM) if sh["emph"] else BASE_ZOOM
        d = nf / FPS
        pmax = float(clip["push"]) if clip.get("push") is not None else PUSH
        push = pmax * min(1.0, d / 6.0) if not sh["emph"] else min(0.03, pmax) * min(1.0, d / 4.0)
        k = angles[i]
        vid, off = source(fa / FPS, fb / FPS, k)
        win = window(cam_samples[k], fa / FPS, fb / FPS, vid, z0, cam_cx[k],
                     float(clip.get("headroom") or HEADROOM))
        p = cdir / f"shot{i:02d}.mp4"
        jobs.append((vid, fa / FPS - off, nf, win, 1 + push, p, grade, calm))
        parts.append(p)
        remap.append((fa / FPS, fb / FPS, pos))
        pos += nf / FPS
    def shoot(job):      # a shot that hasn't changed is kept: new words or music never wait for the picture
        vid, *rest = job
        out, made_from = job[5], job[5].with_suffix(".key")
        key = repr((str(vid.path), vid.path.stat().st_mtime, rest))
        if not (out.exists() and made_from.exists() and made_from.read_text() == key):
            made_from.unlink(missing_ok=True)
            render_shot(*job)
            made_from.write_text(key)

    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) - 1)) as pool:     # the slow part: shots side by side
        list(pool.map(shoot, jobs))
    if held:
        parts.append(cdir / "hold.mp4")
        pos += hold_still(parts[-2], held, parts[-1]) / FPS
    length = pos
    lst = cdir / "list.txt"
    lst.write_text("".join(concat_line(p.resolve()) for p in parts))
    video = cdir / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video)])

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
    for w in words:
        m = (w["s"] + w["e"]) / 2
        for a, b, p0 in remap:
            if a <= m < b:
                cw.append({**w, "at": m, "s": max(0.0, w["s"] - a + p0), "e": min(p0 + b - a, w["e"] - a + p0)})
                break
    cw.sort(key=lambda w: w["s"])     # pieces can come in a different order from the recording
    # where a story skips an aside, the caption starts fresh, with a capital after a finished sentence
    starts = [a for (_, b0), (a, _) in zip(pieces, pieces[1:]) if a - b0 > 0.3]
    for before, w in zip([None, *cw], cw):
        if before is None or any(before["at"] < a <= w["at"] for a in starts):
            w["cut"] = before is not None
            if before is None or _sentence_end(before["w"]):
                w["w"] = w["w"][:1].upper() + w["w"][1:]
    ass = cdir / "captions.ass"
    ass.write_text(caption_ass(cw, length, clip.get("keywords"), bool(clip.get("launch")),
                               cw[-1]["e"] if cw else None, clip.get("context"),
                               max_chars=int(clip.get("cap_chars") or CAP_CHARS),
                               min_page=float(clip.get("cap_min_page") or 0.0)))

    # the voice on the short's own clock, as its own file: the music is set against it
    chain, labels = [], []
    for i, (a, b, _) in enumerate(remap):
        dd = b - a
        fo, fd = dd - 0.018, 0.018
        chain.append(f"[0:a]atrim={a + audio_offset:.4f}:{b + audio_offset:.4f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.012,afade=t=out:st={fo:.4f}:d={fd}[a{i}]")
        labels.append(f"[a{i}]")
    voice = voice or clip.get("voice") or ("mv7" if two_cam else "phone")
    notch = hum_notches(audio, start + audio_offset, end + audio_offset,
                        (room_tone[0] + audio_offset, room_tone[1] + audio_offset) if room_tone else None)
    if notch:
        log(f"    hum removed: {notch.count('bandreject')} narrow notch(es)")
    vchain = ",".join(x for x in (notch, VOICE_CHAINS.get(voice, VOICE_CHAINS["phone"]), LOUD) if x)
    chain.append("".join(labels) + f"concat=n={len(labels)}:v=0:a=1,{vchain},apad,aresample=48000,"
                 "aformat=channel_layouts=stereo[voice]")
    vwav = cdir / "voice.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(audio), "-filter_complex", ";".join(chain), "-map", "[voice]",
         "-t", f"{length:.3f}", str(vwav)])
    last_word = max((w["e"] for w in cw), default=None)
    music = None
    if has_music and cw:
        turns = [t for x in clip.get("turn_at") or [] if (t := clip_time(x)) is not None]
        key = [clip_time(x) for x in clip.get("key_at") or []]
        if len(key) != 2 or None in key:       # not planned: the last sentence is the one that lands
            ends = [j for j, w in enumerate(cw[:-1]) if _sentence_end(w["w"])]
            key = [cw[ends[-1] + 1]["s"] if ends else 0.7 * last_word, last_word]
        music = music_bed(length, vwav, cdir, turns, (key[0], key[1]), last_word, clip.get("mood") or "lift",
                          float(clip.get("music_db") or 0.0))
    # never fade his last word; the music rings out after it
    out_at = min(length - 0.1, max(length - (1.3 if music else 0.35), (last_word or 0.0) + 0.25))
    fc = (f"[0:v]ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[g];"
          f"[2:v]scale={BADGE_SIZE}:{BADGE_SIZE}:flags=lanczos,format=rgba[pba];"
          f"[g][pba]overlay=x={BADGE_X}:y={BADGE_Y}:shortest=1[v];")
    if music:
        fc += (f"[3:a]volume={music['gain_db']:.2f}dB[mu];[1:a][mu]amix=inputs=2:normalize=0:duration=first,"
               f"afade=t=out:st={out_at:.2f}:d={length - out_at:.2f},aresample=48000[aout]")
    else:
        fc += f"[1:a]afade=t=out:st={out_at:.2f}:d={length - out_at:.2f},aresample=48000[aout]"
    final = out_dir / f"{name}.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(vwav), "-loop", "1", "-i", str(BADGE),
         *(["-i", str(music["file"])] if music else []), "-filter_complex", fc, "-map", "[v]", "-map", "[aout]",
         "-c:v", "libx264", "-preset", "faster", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-map_metadata", "-1", "-movflags", "+faststart",
         "-t", f"{length:.3f}", str(final)])
    _hit_loudness(final, cdir)
    thumb = out_dir / f"{name}.jpg"
    end_t = cw[-1]["e"] + 0.2 if cw else 0.3
    make_cover(video, stillest_moment(video, min(end_t, length - 0.6), length - 0.1), clip.get("hook") or clip.get("title") or "", thumb, cdir)
    log(f"    {sum(b - a for a, b in pieces):.1f}s of talk -> {length:.1f}s, {len(segs)} pieces, {len(parts)} shots")
    return {**clip, "file": final.name, "thumbnail": thumb.name, "length": round(length, 2),
            "source_length": round(end - start, 2), "jump_cuts": max(0, len(segs) - 1), "shots": len(parts),
            "style": "human", "angles": sorted({a + 1 for a in angles}), "look": look, "voice": voice,
            "music": music["mood"] if music else "none",
            # for the quality check (clipengine.quality); render.py takes it out before the report is saved
            "_qa": {"ass": str(ass), "words": cw, "cdir": str(cdir),
                    "plan_words": [w for w in words if any(a <= (w["s"] + w["e"]) / 2 <= b for a, b in segs)],
                    **({"voice_stem": str(vwav), "music_stem": str(music["file"]), "music_gain_db": music["gain_db"],
                        "music_gap": music["gap_db"], "talk_end": last_word} if music else {})}}
