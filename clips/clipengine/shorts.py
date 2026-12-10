"""Vertical shorts in the show's "human" style (Jeremy, 2026-12-10).

The rule: keep it Jeremy and the show's ethos (human, real; less preacher, more cool stuff),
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
  * The full PBA badge sits steady in the top-right corner from the first frame (inside the
    apps' safe area, below their top icons).
  * Sound: phone-mic cleanup (rumble, hiss, harsh "s"), gentle compression, -14 LUFS.
  * A light, natural grade: a little contrast and warmth, nothing stylised.

Plan fields used from a moments.json clip: start, end, title, drop_sentences, emphasis
(sentence ids for the held tighter frame), keywords (words to colour), launch (end tag),
broll ([{"at": sentence id or seconds, "image": path, "dur": s, "label": "..."}]).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np

from .brand import BADGE, CREAM, BLACK, RED, FONTS_DIR, ass_color
from .media import VideoInfo, run
from .reframe import track
from .transcribe import FILLERS

FPS = 30
W, H = 1080, 1920

# pacing
MAX_GAP = 0.42          # pauses longer than this are cut
LEAD, TAIL = 0.07, 0.16  # kept around words at a cut
SENTENCE_TAIL = 0.34    # kept after a finished sentence (a breath after a strong line)
MIN_PIECE = 0.35

# framing (zoom 1.0 = the full height of a 16:9 source)
BASE_ZOOM = 1.0
PUSH = 0.035            # slow push over a long shot
EMPH_ZOOM = 1.14        # held tighter frame for an emphasis line
HEADROOM = 0.055        # space above the top of his cap, as a share of the frame height

# layout (1080x1920). Safe area: top ~200 px and bottom ~480 px are covered by app UI.
BADGE_SIZE = 150
BADGE_X, BADGE_Y = W - BADGE_SIZE - 56, 214
CAP_Y = 1335
TAG_Y = 1150
HOOK_Y = 1150


# ---------------------------------------------------------------- cutting

def _sentence_end(word: str) -> bool:
    return bool(re.search(r"[.?!]$", word))


def segments(words: list[dict], start: float, end: float, drop: set[int] | None = None,
             sentences: list[dict] | None = None, max_gap: float = MAX_GAP,
             end_hold: float = 0.0) -> list[tuple[float, float]]:
    """Source ranges to keep: pauses over max_gap and dropped sentences are cut out,
    with a breath kept after finished sentences."""
    dropped = [(x["s"] - 0.01, x["e"] + 0.01) for x in sentences or [] if drop and x["id"] in drop]
    keep = [w for w in words if w["s"] >= start - 0.01 and w["e"] <= end + 0.01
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
        else:   # the last line: hold on him for a beat (his reaction), never into his next words
            tail = max(tail, end_hold)
            later = [w["s"] for w in words if w["s"] > r[-1]["e"] + 0.01]
            nxt = (min(later) - 0.08) if later else r[-1]["e"] + tail
        s0 = max(start - 0.05, r[0]["s"] - LEAD)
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
    if len(allp) >= 5:
        mx = float(np.median([d[0] for d in allp]))
        pts = [d for d in pts if abs(d[0] - mx) < 0.15] or pts
    if not pts:
        pts = allp
    if not pts:
        return 0.5, 0.33, 0.2
    return tuple(float(np.median([d[i] for d in pts])) for i in range(3))


def _cached_track(path: Path, lo: float, hi: float, cdir: Path):
    """Face samples, cached next to the work files: re-editing a short doesn't re-scan the video."""
    key = cdir.parent / "faces" / f"{path.name}-{lo:.2f}-{hi:.2f}.json"
    if key.exists():
        return [(t, tuple(d) if d else None) for t, d in json.loads(key.read_text())]
    tr = track(path, lo, hi)
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps([(t, list(d) if d else None) for t, d in tr]))
    return tr


def window(samples, t0: float, t1: float, vid: VideoInfo, zoom: float, base_cx: float) -> dict:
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
    y = float(np.clip(cap_top - HEADROOM * ch, 0, vid.height - ch))
    eye_y = (cy - fh * 0.12) * vid.height
    return {"x": x, "y": y, "w": cw, "h": ch, "px": float(np.clip((cx * vid.width - x) / cw, 0, 1)),
            "py": float(np.clip((cap_top - y) / ch, 0, 1)), "eye": (eye_y - y) / ch}


def render_shot(vid: VideoInfo, src_t: float, n_frames: int, win: dict, z1: float, out: Path,
                grade: str) -> None:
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
    vf = (f"fps={FPS},crop={win['w']}:{win['h']}:{win['x']:.0f}:{win['y']:.0f},"
          f"scale={up_w}:{up_h}:flags=bicubic,"
          f"zoompan=z='{zexpr}':x='{px:.4f}*(iw-iw/zoom)':y='{py:.4f}*(ih-ih/zoom)':d=1:s={W}x{H}:fps={FPS},"
          f"setsar=1{grade}")
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, src_t):.3f}", "-i", str(vid.path),
         "-vf", vf, "-frames:v", str(n), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
         "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)])


GRADE = (",eq=contrast=1.05:saturation=1.04:gamma=0.99,"
         "colorbalance=rs=0.015:gs=0.005:bs=-0.02:rm=0.01:bm=-0.01,"
         "unsharp=5:5:0.35:5:5:0")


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


def _clean(w: str) -> str:
    w = w.replace("{", "(").replace("}", ")").replace("\\", "/")
    return re.sub(r"[,;:]+$", "", w)


def phrases(words: list[dict], max_words: int = 4, max_chars: int = 22) -> list[list[dict]]:
    """Caption pages that follow how he talks: break on punctuation and pauses; when a run is
    too long, split it where he breathes (the biggest gap), never after a weak word."""
    ws = [w for w in words if re.sub(r"[^a-z']", "", w["w"].lower()) not in FILLERS]
    runs, cur = [], []
    for i, w in enumerate(ws):
        cur.append(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        if re.search(r"[.?!,;:]$", w["w"]) or nxt is None or nxt["s"] - w["e"] > 0.28:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)

    def fits(p):
        return len(p) <= max_words and sum(len(x["w"]) + 1 for x in p) - 1 <= max_chars + 2

    def split(run):
        if fits(run):
            return [run]
        best, score = None, -9.0
        for k in range(1, len(run)):
            left, right = run[:k], run[k:]
            gap = right[0]["s"] - left[-1]["e"]
            bare = re.sub(r"[^a-z']", "", left[-1]["w"].lower())
            sc = min(gap, 0.25) * 8 - (3 if bare in WEAK else 0) - abs(len(left) - len(right)) * 0.9
            if len(left) == 1 or len(right) == 1:
                sc -= 2
            if sc > score:
                best, score = k, sc
        return split(run[:best]) + split(run[best:])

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
            if (short and gap < 0.6 and not re.search(r"[.?!,;:]$", prev[-1]["w"]) and len(both) <= max_words + 1
                    and sum(len(x["w"]) + 1 for x in both) - 1 <= max_chars + 2):
                merged[-1] = both
                continue
        merged.append(p)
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


def caption_ass(words: list[dict], length: float, keywords: list[str] | None = None,
                launch: bool = False, last_word_end: float | None = None, hook: str | None = None,
                hook_len: float = 2.6) -> str:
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
Style: Cap,Inter,82,&H00FFFFFF,&H00FFFFFF,&H00141414,&H80000000,-1,0,0,0,100,100,0,0,1,5.5,1.5,5,80,80,0,1
Style: Hook,Anton,104,{black},{black},{cream},{cream},0,0,0,0,100,100,1,0,3,22,0,5,70,70,0,1
Style: Tag,Inter,40,{black},{black},{cream},{cream},-1,0,0,0,100,100,1.5,0,3,16,0,5,60,60,0,1
Style: TagName,Anton,84,{cream},{cream},{black},{black},0,0,0,0,100,100,1.5,0,3,16,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [head]
    pg = phrases(words)
    tag_at = min(length - 0.9, (last_word_end or length) + 0.05) if launch and length > 6 else length
    for k, page in enumerate(pg):
        s = max(0.0, page[0]["s"] - 0.05)
        nxt = pg[k + 1][0]["s"] - 0.05 if k + 1 < len(pg) else length
        e = min(length, nxt, page[-1]["e"] + 0.45, tag_at)
        if e - s < 0.12:
            e = min(length, s + 0.12)
        ki = _key_index(page, kw)
        txt = []
        for i, w in enumerate(page):
            t = _clean(w["w"])
            if i == ki:
                t = r"{\c" + red + "&}" + t + r"{\c&HFFFFFF&}"
            txt.append(t)
        fade = r"\fad(70,0)" if s > 0.1 else ""      # the first words are there on the very first frame
        lines.append(f"Dialogue: 0,{_ts(s if s > 0.1 else 0)},{_ts(e)},Cap,,0,0,0,,{{\\pos({W // 2},{CAP_Y}){fade}}}" + " ".join(txt))
    if hook:
        # the hook, as a sturdy headline on his chest for the first seconds (sound-off viewers decide here)
        hook_end = min(hook_len, length)
        lines.append(f"Dialogue: 3,{_ts(0)},{_ts(hook_end)},Hook,,0,0,0,,"
                     f"{{\\an5\\pos({W // 2},{HOOK_Y})\\fad(0,160)}}{_clean(hook).upper()}")
    if launch and length > 6:
        a = min(length - 0.9, (last_word_end or length) + 0.05)
        lines.append(f"Dialogue: 2,{_ts(a)},{_ts(length)},TagName,,0,0,0,,"
                     f"{{\\an5\\pos({W // 2},{CAP_Y - 20})\\fad(180,0)}}PASTOR BUILDS APPS")
        lines.append(f"Dialogue: 2,{_ts(a + 0.12)},{_ts(length)},Tag,,0,0,0,,"
                     f"{{\\an5\\pos({W // 2},{CAP_Y + 78})\\fad(180,0)}}NEW SHOW  ·  LAUNCHING SOON")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- sound

VOICE_CHAIN = ("highpass=f=80,lowpass=f=15500,"
               "afftdn=nr=8:nf=-42:tn=1,"
               "equalizer=f=220:t=q:w=1.2:g=-1.5,equalizer=f=3200:t=q:w=1.4:g=1.5,"
               "deesser=i=0.35:m=0.5:f=0.5,"
               "acompressor=threshold=-21dB:ratio=2.6:attack=12:release=140:makeup=1.5,"
               "loudnorm=I=-14:TP=-1.5:LRA=8")


def _integrated(path: Path) -> float | None:
    import subprocess
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-map", "0:a", "-af", "ebur128", "-f", "null", "-"],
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
         "-af", f"volume={target - i:.2f}dB,alimiter=limit=0.89:attack=3:release=60,aresample=48000",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)])
    tmp.replace(final)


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
Style: Cover,Anton,128,{black},{black},{cream},{cream},0,0,0,0,100,100,1,0,3,26,0,5,60,60,0,1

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
    return str(p).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def render_short(n: int, clip: dict, sources: list[tuple[VideoInfo, float]], audio: Path, audio_offset: float,
                 words: list[dict], work: Path, out_dir: Path, name: str, log=print,
                 sentences: list[dict] | None = None) -> dict:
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
        segs += segments(words, a, b, set(clip.get("drop_sentences") or []), sentences, end_hold=hold)
    start, end = pieces[0][0], pieces[-1][1]
    emph = [(sents[i]["s"], sents[i]["e"]) for i in clip.get("emphasis") or [] if i in sents]
    shots = shots_for(segs, emph)
    cdir = work / f"short{n:02d}"
    cdir.mkdir(parents=True, exist_ok=True)

    def source(t0, t1):
        for v, off in sources:
            if off - 0.01 <= t0 and t1 <= off + v.duration + 0.01:
                return v, off
        raise RuntimeError(f"no video covers {t0:.2f}-{t1:.2f}s")

    samples, found = [], 0
    for v, off in sources:
        mine = [(a, b) for a, b in segs if off - 0.01 <= a and b <= off + v.duration + 0.01]
        if not mine:
            continue
        lo = max(off, min(a for a, _ in mine) - 0.5)
        hi = min(off + v.duration, max(b for _, b in mine) + 0.5)
        tr = _cached_track(v.path, lo - off, hi - off, cdir)
        samples += [(t + off, d) for t, d in tr]
        found += sum(1 for _, d in tr if d)
    samples.sort(key=lambda x: x[0])
    log(f"    face found in {found}/{len(samples)} sampled frames")
    base_cx = _face_stats(samples, start, end)[0]

    parts, remap, pos = [], [], 0.0
    for i, sh in enumerate(shots):
        fa, fb = round(sh["s"] * FPS), round(sh["e"] * FPS)
        nf = fb - fa
        if nf < 2:
            continue
        z0 = EMPH_ZOOM if sh["emph"] else BASE_ZOOM
        d = nf / FPS
        push = PUSH * min(1.0, d / 6.0) if not sh["emph"] else 0.03 * min(1.0, d / 4.0)
        vid, off = source(fa / FPS, fb / FPS)
        win = window(samples, fa / FPS, fb / FPS, vid, z0, base_cx)
        p = cdir / f"shot{i:02d}.mp4"
        render_shot(vid, fa / FPS - off, nf, win, 1 + push, p, GRADE)
        parts.append(p)
        remap.append((fa / FPS, fb / FPS, pos))
        pos += nf / FPS
    length = pos
    lst = cdir / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    video = cdir / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video)])

    def clip_time(t):
        for a, b, p0 in remap:
            if a - 0.02 <= t <= b + 0.02:
                return p0 + max(0.0, t - a)
        return None

    # cutaways to his real screens (plan "broll"): his voice keeps going underneath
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
                cw.append({**w, "s": max(0.0, w["s"] - a + p0), "e": min(p0 + b - a, w["e"] - a + p0)})
                break
    ass = cdir / "captions.ass"
    ass.write_text(caption_ass(cw, length, clip.get("keywords"), bool(clip.get("launch")),
                               cw[-1]["e"] if cw else None, clip.get("hook")))

    chain, labels = [], []
    for i, (a, b, _) in enumerate(remap):
        dd = b - a
        chain.append(f"[1:a]atrim={a + audio_offset:.4f}:{b + audio_offset:.4f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.012,afade=t=out:st={max(0, dd - 0.018):.4f}:d=0.018[a{i}]")
        labels.append(f"[a{i}]")
    chain.append("".join(labels) + f"concat=n={len(labels)}:v=0:a=1,{VOICE_CHAIN},"
                 f"afade=t=out:st={max(0, length - 0.25):.2f}:d=0.25,aresample=48000[aout]")
    fc = (f"[0:v]ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[g];"
          f"[2:v]scale={BADGE_SIZE}:{BADGE_SIZE}:flags=lanczos,format=rgba[pba];"
          f"[g][pba]overlay=x={BADGE_X}:y={BADGE_Y}:shortest=1[v];" + ";".join(chain))
    final = out_dir / f"{name}.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio), "-loop", "1", "-i", str(BADGE),
         "-filter_complex", fc, "-map", "[v]", "-map", "[aout]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-map_metadata", "-1", "-movflags", "+faststart",
         "-t", f"{length:.3f}", str(final)])
    _hit_loudness(final, cdir)
    thumb = out_dir / f"{name}.jpg"
    end_t = cw[-1]["e"] + 0.45 if cw else 0.6
    make_cover(video, min(end_t, length - 0.1), clip.get("hook") or clip.get("title") or "", thumb, cdir)
    log(f"    {sum(b - a for a, b in pieces):.1f}s of talk -> {length:.1f}s, {len(segs)} pieces, {len(parts)} shots")
    return {**clip, "file": final.name, "thumbnail": thumb.name, "length": round(length, 2),
            "source_length": round(end - start, 2), "jump_cuts": max(0, len(segs) - 1), "shots": len(parts),
            "style": "human"}
