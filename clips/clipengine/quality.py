"""The quality gate: every short is checked against the house bar before anyone sees it.

the house bar (2026-12-10/11): keep it them, human and real, at the standard of the great creators
(Wes Huff, Riley Brown, Jefferson Fisher, Diary of a CEO). His notes on earlier rounds turned into checks:

  hook        his claim is on screen from the first frame, he starts talking at once, no warm-up word
              ("So", "Um", "And"), and the first thing he says carries the hook's words
  opening     he is looking at the lens in the first second (a short that opens looking down or away dies)
  framing     no odd close-ups, nothing of the face or head cut off, the badge never sits on the speaker's face
  captions    every caption page fits the frame, sits in the apps' safe zone, stays long enough to read,
              never covers the speaker's face; the hook headline never covers the speaker's face
  audio       -14 LUFS (+-1), peaks under -1 dBTP, an even level (no loud/quiet swings), no long dead air
  badge       the full show badge is in the top-right corner at the start, middle and end
  calm        no flashing (big brightness jumps), no black frames: no gizmos and gadgets
  length      one whole thought: any length from 6 to 90 s
  ending      at least 0.6 s after the last word (cut off sooner = a fail, fixed by holding longer),
              ending on a finished sentence
  music       the show's own music sits about 12 dB under the voice while they talk (felt, never over
              the words); closer than 6 dB, or 4 dB louder than planned, is a fail (turned down and re-made)

What a machine can and can't know (truth first): these checks MEASURE the finished file. They catch every
mistake the host has called out so far. They can't feel whether a line is moving or funny; that part of the
score is an estimate, calibrated on the first studio's own ratings (its first test shorts were rated 0.7; the remade
phone-footage shorts were estimated ~6.5). It is labelled as an estimate everywhere it is written.

    python -m clipengine.quality <short.mp4 or folder> [...]   # check finished shorts, print the report
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

from .playbook import rule


import numpy as np

W, H = 1080, 1920
SAFE_TOP, SAFE_BOTTOM = 200, 1440        # the apps' own buttons and text cover the rest
WARMUP = {"so", "um", "uh", "and", "but", "like", "well", "okay", "ok", "yeah", "anyway", "alright", "right"}

# Severity: "fail" = not the bar (fix it or hold it back); "warn" = worth knowing, costs a little.
PENALTY = {"fail": 1.0, "warn": 0.3, "pass": 0.0}
# Checks whose failure means the short is held back if the fixes don't work.
CAP = 0.4                                # cap crown above the face box, in face heights
# measured on one host: measure it again on a second person's footage
CAP_SIDE = 0.26                          # the same on a turned head: the box sits higher (0.10-0.22 seen on 30 frames)


def crown(f: dict) -> float:
    """Where the top of the head is, in pixels from the top of the frame."""
    return f["y0"] - (CAP_SIDE if abs(f.get("yaw") or 0.0) > 0.4 else CAP) * f["h"]


SILENT_MOST = 6.0      # seconds without a caption that no pause explains
BLOCKING = {"silent", "opening", "cut_off", "badge", "flash", "length", "badge_on_face", "banned_words"}



def banned_hits(*texts: str) -> list[str]:
    """The studio's banned words (studio.json "banned_words") found in any of these texts: case-insensitive,
    inside longer words too. A hit holds a short back and puts a red check in the publish kit."""
    from .studio import CURRENT
    blob = " ".join(t for t in texts if t).lower()
    return [b for b in CURRENT.banned_words if b in blob]


# ---------------------------------------------------------------- measuring

def _probe_duration(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _frames(p: Path, fps: float, w: int, h: int, start: float = 0.0, dur: float | None = None,
            pix: str = "gray") -> np.ndarray:
    ch = 3 if pix == "bgr24" else 1
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", *(["-t", f"{dur:.3f}"] if dur else []), "-i", str(p),
           "-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", pix, "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (w * h * ch)
    a = np.frombuffer(raw[: n * w * h * ch], np.uint8)
    return a.reshape(n, h, w, ch) if ch == 3 else a.reshape(n, h, w)


def allowed_away(clip: dict) -> bool:
    """A short that opens by showing the place: the speaker is looking at it, not at the lens."""
    return bool(clip.get("split") or clip.get("room"))


def faces(p: Path, fps: float = 4.0) -> list[dict | None]:
    """Face boxes in the finished vertical frame (1080x1920 pixels) with a head-turn estimate.
    yaw: 0 = facing the lens; ~0.35+ = turned clearly away. pitch: nose low between eyes and mouth =
    looking down."""
    import cv2
    from .reframe import YUNET
    fw, fh = 360, 640
    frames = _frames(p, fps, fw, fh, pix="bgr24")
    if not YUNET.exists() or not hasattr(cv2, "FaceDetectorYN"):
        return [None] * len(frames)
    det = cv2.FaceDetectorYN.create(str(YUNET), "", (fw, fh), 0.6)
    sx, sy = W / fw, H / fh
    out = []
    for i, f in enumerate(frames):
        _, found = det.detect(np.ascontiguousarray(f))
        if found is None or not len(found):
            out.append(None)
            continue
        b = max(found, key=lambda r: r[2] * r[3] * r[-1])
        x, y, w, h = b[:4]
        rex, rey, lex, ley, nx, ny, rmx, rmy, lmx, lmy = b[4:14]
        eye_mid_x, eye_d = (rex + lex) / 2, max(1.0, abs(lex - rex))
        yaw = float((nx - eye_mid_x) / eye_d)
        eye_y, mouth_y = (rey + ley) / 2, (rmy + lmy) / 2
        pitch = float((ny - eye_y) / max(1.0, mouth_y - eye_y))    # ~0.5-0.6 straight on; high = looking down
        out.append({"t": i / fps, "x0": x * sx, "y0": y * sy, "x1": (x + w) * sx, "y1": (y + h) * sy,
                    "h": h * sy, "yaw": yaw, "pitch": pitch, "conf": float(b[-1])})
    return out


def loudness(p: Path) -> dict:
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(p), "-map", "0:a:0", "-af", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True)
    tail = r.stderr[r.stderr.rfind("Summary:"):]

    def num(pat):
        m = re.search(pat, tail)
        return float(m.group(1)) if m else None
    # momentary (400 ms) loudness over time, to find dips and jumps while talking
    body = r.stderr[: r.stderr.rfind("Summary:")]
    mo = [float(x) for x in re.findall(r"\bM:\s*(-?[\d.]+)", body)]
    sh = [float(x) for x in re.findall(r"\bS:\s*(-?[\d.]+)", body)]   # short-term (3 s)
    return {"I": num(r"I:\s+(-?[\d.]+) LUFS"), "LRA": num(r"LRA:\s+(-?[\d.]+) LU"),
            "TP": num(r"Peak:\s+(-?[\d.]+) dBFS"), "M": mo, "S": sh}


def _lufs(p: Path, upto: float | None = None) -> float | None:
    r = subprocess.run(["ffmpeg", "-nostats", *(["-t", f"{upto:.3f}"] if upto else []), "-i", str(p),
                        "-map", "0:a:0", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else None


def black_frames(p: Path) -> float:
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(p), "-vf", "blackdetect=d=0.08:pix_th=0.06",
                        "-an", "-f", "null", "-"], capture_output=True, text=True)
    return sum(float(x) for x in re.findall(r"black_duration:([\d.]+)", r.stderr))


def flashes(p: Path) -> tuple[int, float]:
    """(number of flashes, most flashes in any one second). A flash = the picture's brightness jumps by
    more than 20 % of full scale between two frames and comes back within a third of a second."""
    fr = _frames(p, 30, 36, 64).astype(np.float32)
    if len(fr) < 3:
        return 0, 0.0
    lum = fr.mean(axis=(1, 2))
    d = np.diff(lum)
    big = np.where(np.abs(d) > 51)[0]
    events = []
    for i in big:
        back = [j for j in big if i < j <= i + 10 and np.sign(d[j]) != np.sign(d[i])]
        if back:
            events.append(i)
    events = sorted(set(events))
    worst = max((sum(1 for e in events if s <= e < s + 30) for s in range(0, len(lum), 5)), default=0)
    return len(events), float(worst)


def badge_match(p: Path, dur: float) -> list[float]:
    """How closely the top-right corner matches the show badge at the start, middle and end
    (mean absolute difference on the badge's solid pixels, 0 = identical, ~>40 = not there)."""
    from PIL import Image
    from .brand import BADGE
    from .shorts import BADGE_SIZE, BADGE_X, BADGE_Y
    ref = Image.open(BADGE).convert("RGBA").resize((BADGE_SIZE, BADGE_SIZE), Image.LANCZOS)
    ra = np.asarray(ref).astype(np.float32)
    solid = ra[..., 3] > 250
    out = []
    for t in (min(0.3, dur / 4), dur / 2, max(0.0, dur - 0.4)):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(p), "-frames:v", "1",
                              "-vf", f"crop={BADGE_SIZE}:{BADGE_SIZE}:{BADGE_X}:{BADGE_Y}", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) < BADGE_SIZE * BADGE_SIZE * 3:
            out.append(255.0)
            continue
        got = np.frombuffer(raw, np.uint8).reshape(BADGE_SIZE, BADGE_SIZE, 3).astype(np.float32)
        out.append(float(np.abs(got[solid] - ra[..., :3][solid]).mean()))
    return out


def caption_pages(ass_text: str) -> list[dict]:
    """Dialogue events from the short's captions file: style, start, end, x, y, plain text."""
    def sec(ts):
        h, m, s = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    out = []
    for line in ass_text.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        style, a, b, text = parts[3], sec(parts[1]), sec(parts[2]), parts[9]
        pos = re.search(r"\\pos\((\d+),(\d+)\)", text)
        plain = re.sub(r"\{[^}]*\}", "", text)
        out.append({"style": style, "s": a, "e": b, "x": int(pos.group(1)) if pos else W // 2,
                    "y": int(pos.group(2)) if pos else H // 2, "lines": plain.split(r"\N")})
    return out


def style_sizes(ass_text: str) -> dict[str, int]:
    """Font size of each style in a captions file (libass: the line height in px)."""
    out = {}
    for line in ass_text.splitlines():
        if line.startswith("Style:"):
            f = line[6:].split(",")
            try:
                out[f[0].strip()] = int(float(f[2]))
            except (IndexError, ValueError):
                pass
    return out


def _text_width(text: str, font: Path, size: int, spacing: float = 0.0) -> float:
    from PIL import ImageFont
    # libass sizes a font by its full line height (ascent + descent), not its em: scale the same way
    f = ImageFont.truetype(str(font), size)
    a, d = f.getmetrics()
    return f.getlength(text) * size / max(1, a + d) + spacing * max(0, len(text) - 1)


# style -> (font file, size, letter spacing, box padding each side, line height)
def _styles():
    from .brand import FONTS_DIR, DISPLAY_FILE
    return {"Cap": (FONTS_DIR / "Inter-Bold.otf", 90, 0, 6, 100),
            "Hook": (DISPLAY_FILE, 118, 1, 22, 150),
            "TagName": (DISPLAY_FILE, 84, 1.5, 16, 110),
            "Tag": (FONTS_DIR / "Inter-Bold.otf", 40, 1.5, 16, 48)}


# ---------------------------------------------------------------- the checks

def _ck(cid: str, label: str, level: str, detail: str, fix: str | None = None) -> dict:
    return {"id": cid, "label": label, "level": level, "detail": detail, **({"fix": fix} if fix else {})}


def check(video: Path, ass_text: str | None = None, words: list[dict] | None = None, clip: dict | None = None,
          footage: dict | None = None) -> dict:
    """Check one finished short. words = the caption words on the short's own clock (optional: without them
    the hook/ending checks use the captions file). Returns {"checks": [...], "score": ..., ...}."""
    clip = clip or {}
    dur = _probe_duration(video)
    checks = []
    caps = caption_pages(ass_text) if ass_text else []
    cap_pages = [c for c in caps if c["style"] == "Cap"]
    if not words and cap_pages:
        words = [{"w": c["lines"][0].split()[0] if c["lines"][0].split() else "", "s": c["s"], "e": c["e"]}
                 for c in cap_pages]
    words = words or []

    # length
    # one whole thought, any length (the host, 2026-12-18: "don't force the time"); only a fragment or a ramble
    if dur < 6 or dur > 90:
        checks.append(_ck("length", "Length", "fail", f"{dur:.1f} s (held back under 6 s or over 90 s)"))
    else:
        checks.append(_ck("length", "Length", "pass", f"{dur:.1f} s"))

    # a stretch with nothing said in it: the voice was lost (a short once played its first 18 s on music alone)
    if ass_text is not None:
        marks = sorted([(c["s"], c["e"]) for c in cap_pages])
        at, quiet, where = 0.0, 0.0, 0.0
        for a, b in marks + [(dur, dur)]:
            if a - at > quiet:
                quiet, where = a - at, at
            at = max(at, b)
        checks.append(_ck("silent", "Somebody is talking all the way through", "fail" if quiet > SILENT_MOST else "pass",
                          f"nothing is said or captioned for {quiet:.0f} s from {where:.0f} s" if quiet > SILENT_MOST else
                          f"longest pause between captions {quiet:.1f} s"))

    # words this studio never allows (studio.json "banned_words"): on screen, said, or in the post
    on_screen = " ".join(" ".join(c["lines"]) for c in caps)
    hits = banned_hits(on_screen, " ".join(w.get("w", "") for w in words or []), *[clip.get(k, "") for k in ("title", "caption", "hook")], *(clip.get("hashtags") or []))
    checks.append(_ck("banned_words", "No banned words", "fail" if hits else "pass",
                      f"says \"{', '.join(hits)}\" (this show's rule: never on anything it makes)" if hits else "clear"))

    # hook: claim on screen from frame 0, talking at once, no warm-up word, first words carry the hook
    hook_ev = [c for c in caps if c["style"] == "Hook"]
    first_w = words[0] if words else None
    issues, level = [], "pass"
    if len(hook_ev) and caps and any(c["style"] == "Cap" and c["s"] < hook_ev[0]["e"] for c in caps):
        issues.append("a headline sits over the captions (two layers of writing)")
        level = "fail"
    if first_w and first_w["s"] > 0.6:
        issues.append(f"first word comes at {first_w['s']:.1f} s")
        level = "fail" if first_w["s"] > 1.2 else max(level, "warn", key=PENALTY.get)
    bare = re.sub(r"[^a-z']", "", (first_w or {}).get("w", "").lower())
    if bare in WARMUP:
        issues.append(f"opens on a warm-up word (\"{first_w['w']}\")")
        level = "fail"
    if hook_ev and clip.get("hook") and words:
        stop = {"a", "an", "the", "to", "of", "my", "i", "is", "for", "and", "what", "did", "me", "it", "has", "one"}
        hw = {re.sub(r"[^a-z0-9]", "", x.lower()) for x in clip["hook"].split()} - stop - {""}
        said = {re.sub(r"[^a-z0-9]", "", w["w"].lower()) for w in words if w["s"] < 2.0}
        said |= {re.sub(r"[^a-z0-9]", "", w["w"].lower().replace(",", "")) for w in words if w["s"] < 2.0}
        if hw and not (hw & said):
            issues.append("the first 2 s don't say the hook's words (the headline carries it alone)")
            level = max(level, "warn", key=PENALTY.get)
    checks.append(_ck("hook", "Hook in the first 2 seconds", level,
                      "; ".join(issues) or f"headline on frame 1, talking starts at {first_w['s'] if first_w else 0:.1f} s",
                      "warmup" if bare in WARMUP else None))

    # faces: opening, framing. A box far from his usual size is a hand, a poster or the mic: left out.
    fs = faces(video)
    sizes = [f["h"] for f in fs if f]
    if len(sizes) >= 5:
        med_h = float(np.median(sizes))
        fs = [f if f and 0.6 * med_h <= f["h"] <= 1.45 * med_h else None for f in fs]
    open_fs = fs[:5]                                       # the first ~1.2 s
    seen = [f for f in open_fs if f]
    away = [f for f in seen if abs(f["yaw"]) > 0.33 or f["pitch"] > 0.78]
    if len(seen) < max(1, len(open_fs) - 1) and (clip or {}).get("keep_opening") and allowed_away(clip):
        checks.append(_ck("opening", "Opens on the speaker, looking at you", "warn",
                          "the speaker looks around the room as it opens, which the plan asks for"))
    elif len(seen) < max(1, len(open_fs) - 1):
        checks.append(_ck("opening", "Opens on the speaker, looking at you", "fail",
                          f"the speaker's face isn't clear in {len(open_fs) - len(seen)} of the first {len(open_fs)} frames checked",
                          "skip_first_line"))
    elif len(away) >= 2 and (clip or {}).get("keep_opening"):
        checks.append(_ck("opening", "Opens on the speaker, looking at you", "warn",
                          "the speaker looks away in the first second; the line was kept because the next one "
                          "needs it"))
    elif len(away) >= 2:
        checks.append(_ck("opening", "Opens on the speaker, looking at you", "fail",
                          "the speaker looks away or down in the first second", "skip_first_line"))
    else:
        checks.append(_ck("opening", "Opens on the speaker, looking at you", "pass",
                          f"face found in {len(seen)}/{len(open_fs)} opening frames, facing the lens"))
    allf = [f for f in fs if f]
    found = len(allf) / max(1, len(fs))
    if not allf:
        checks.append(_ck("close_up", "No odd close-ups", "warn", "couldn't find the speaker's face to measure"))
    else:
        # The house frame (head and chest, whole cap, from the full height of a 16:9 phone video) puts his
        # face box at ~29-31 % of the frame height. The first trailer's 1.2x punch-ins (rated 0.7) went to ~37 %+.
        hs = np.array([f["h"] for f in allf]) / H
        med, p90 = float(np.median(hs)), float(np.percentile(hs, 90))
        jump = p90 / med if med else 1.0
        full = float((footage or {}).get("source_face") or 0) >= 0.35     # the camera's whole picture is this close: no wider one exists
        lvl = "fail" if p90 > 0.40 or jump > 1.25 else "warn" if p90 > 0.36 or jump > 1.15 else "pass"
        checks.append(_ck("close_up", "No odd close-ups or punch-ins", lvl,
                          f"face is {med * 100:.0f}% of the frame height, tightest {p90 * 100:.0f}% "
                          f"(house frame ~30%, punch-ins ~37%+)", "wider" if lvl != "pass" and not full else None))
        # the head's crown sits about 0.4 face-heights above the detector's box (measured on his footage)
        cut = [f for f in allf if crown(f) < 4 or f["x0"] < 4 or f["x1"] > W - 4]
        share = len(cut) / len(allf)
        lvl = "fail" if share > 0.15 else "warn" if share > 0.03 else "pass"
        checks.append(_ck("cut_off", "Nothing of the face or head cut off", lvl,
                          f"head or face touches the edge in {share * 100:.0f}% of frames" if cut else
                          "whole face and head in frame throughout", "headroom" if lvl != "pass" else None))
        from .shorts import BADGE_SIZE, BADGE_X, BADGE_Y
        on = [f for f in allf if f["x1"] > BADGE_X and f["x0"] < BADGE_X + BADGE_SIZE
              and f["y1"] > BADGE_Y and crown(f) < BADGE_Y + BADGE_SIZE]
        lvl = "fail" if len(on) / len(allf) > 0.1 else "warn" if on else "pass"
        checks.append(_ck("badge_on_face", "Badge clear of the speaker's face", lvl,
                          f"badge overlaps the speaker's head in {len(on)} of {len(allf)} frames" if on else "clear"))
        if found < 0.6:
            checks.append(_ck("presence", "He's on screen", "warn",
                              f"face found in only {found * 100:.0f}% of frames (b-roll, or turned away)"))

    # the recording against the edit: a word that was said but isn't in the short
    lost = (footage or {}).get("lost_voice")
    lost = [x for x in lost if x.get("word", True)] if lost is not None else None
    if lost:
        checks.append(_ck("lost_words", "Every word that was said is there", "fail",
                          "clear voice was cut out near: " + "; ".join(f"\"{x['near']}\" ({x['at']:.1f} s)" for x in lost[:4])))
    elif lost == []:
        checks.append(_ck("lost_words", "Every word that was said is there", "pass", "no clear voice in the cuts"))

    # captions
    if caps:
        st = _styles()
        sizes = style_sizes(ass_text)
        for name, size in sizes.items():          # measure with the sizes the file really uses
            if name in st:
                font, _, sp, pad, lh = st[name]
                st[name] = (font, size, sp, pad, round(lh * size / _styles()[name][1]))
        wide, unsafe, fast, on_face, hook_face, buttons = [], [], [], [], [], []
        right_clear = rule("SH-SAFE-ZONES")["right"]
        for c in caps:
            font, size, sp, pad, lh = st.get(c["style"], st["Cap"])
            for ln in c["lines"]:
                tw = _text_width(ln, font, size, sp) + 2 * pad
                if tw > W - 2 * 60:
                    wide.append(ln)
                elif c["style"] == "Cap" and W / 2 + tw / 2 > W - right_clear:
                    buttons.append(ln)          # centred line running under the like/comment/share column
            top = c["y"] - lh * len(c["lines"]) / 2
            bot = c["y"] + lh * len(c["lines"]) / 2
            if top < SAFE_TOP or bot > SAFE_BOTTOM:
                unsafe.append(" ".join(c["lines"]))
            if c["style"] in ("Cap", "Hook"):
                during = [f for f in fs if f and c["s"] <= f["t"] <= c["e"]]
                chin = max((f["y1"] for f in during), default=0)
                # covering his mouth or chin, not just touching the bottom of the face box
                if len(during) >= 2 or (during and c["e"] - c["s"] < 0.5):
                    chin = float(np.median([f["y1"] for f in during]))
                if during and top < chin - 0.2 * float(np.median([f["h"] for f in during])):
                    (on_face if c["style"] == "Cap" else hook_face).append(" ".join(c["lines"]))
            if c["style"] == "Cap":
                n = len(" ".join(c["lines"]).split())
                if c["e"] - c["s"] < (0.3 if n == 1 else 0.45) or n / max(0.01, c["e"] - c["s"]) > 6.5:
                    fast.append(" ".join(c["lines"]))
        issues, lvl, fix = [], "pass", None
        if wide:
            issues.append(f"{len(wide)} line(s) too wide for the frame (\"{wide[0]}\")")
            lvl, fix = "fail", "narrow_captions"
        if unsafe:
            issues.append(f"{len(unsafe)} outside the apps' safe zone")
            lvl = "fail"
        if on_face or hook_face:
            issues.append(f"{len(on_face) + len(hook_face)} cover the speaker's face"
                          + (" (the hook headline)" if hook_face else ""))
            lvl = "fail"
            fix = fix or ("hook_lower" if hook_face else None)
        if buttons:
            issues.append(f"{len(buttons)} line(s) run under the apps' like/comment buttons (\"{buttons[0]}\")")
            lvl = max(lvl, "warn", key=PENALTY.get)
            fix = fix or "narrow_captions"
        small_min = rule("SH-CAPTION-SIZE")[0] * H
        if cap_pages and sizes.get("Cap", st["Cap"][1]) < small_min:
            issues.append(f"captions {sizes['Cap']} px tall: under {small_min:.0f} px (BBC's floor for vertical "
                          "video), hard to read on a phone")
            lvl = max(lvl, "warn", key=PENALTY.get)
        if fast:
            issues.append(f"{len(fast)} page(s) flash by too fast to read (\"{fast[0]}\")")
            lvl = max(lvl, "warn", key=PENALTY.get)
            fix = fix or "steady_captions"
        checks.append(_ck("captions", "Captions readable and in the safe zone", lvl,
                          "; ".join(issues) or f"{len(cap_pages)} pages, all fit, all readable, none on the speaker's face", fix))

    # audio
    L = loudness(video)
    issues, lvl, fix = [], "pass", None
    if L["I"] is None:
        issues.append("no sound found")
        lvl = "fail"
    else:
        if abs(L["I"] + 14) > 1.0:
            issues.append(f"{L['I']:.1f} LUFS (target -14)")
            lvl, fix = "fail", "loudness"
        if L["TP"] is not None and L["TP"] > -0.9:
            issues.append(f"peaks at {L['TP']:.1f} dBTP (keep under -1)")
            lvl, fix = "fail", "loudness"
        m = np.array(L["M"][4:]) if len(L["M"]) > 6 else np.array(L["M"])   # skip the meter's first 0.4 s
        s3 = np.array(L["S"][30:])                     # the 3 s meter settles after 3 s
        talk = s3[s3 > -40] if len(s3) else s3
        if len(talk) > 10:
            spread = float(np.percentile(talk, 90) - np.percentile(talk, 10))
            if spread > 6:
                issues.append(f"level swings {spread:.0f} dB while talking")
                lvl = max(lvl, "warn", key=PENALTY.get)
        if len(m) > 10:
            dead = _longest_run(m < -45) / 10.0    # ebur128 logs every 0.1 s
            if dead > 1.2 and dur > 0 and dead < dur - 1.0:
                issues.append(f"{dead:.1f} s of dead air")
                lvl = max(lvl, "warn", key=PENALTY.get)
    checks.append(_ck("audio", "Even, broadcast-level sound", lvl,
                      "; ".join(issues) or f"{L['I']:.1f} LUFS, peaks {L['TP']:.1f} dBTP, even level", fix))

    # badge
    bm = badge_match(video, dur)
    bad = [i for i, v in enumerate(bm) if v > 40]
    checks.append(_ck("badge", "Full show badge in the corner", "fail" if bad else "pass",
                      f"missing or covered at the {', '.join(['start', 'middle', 'end'][i] for i in bad)}" if bad
                      else "there at the start, middle and end"))

    # calm: no flashing, no black
    nf, worst = flashes(video)
    blk = black_frames(video)
    issues, lvl = [], "pass"
    if nf:
        issues.append(f"{nf} flash(es), up to {worst:.0f} in one second")
        lvl = "fail" if worst >= 3 else "warn"
    if blk > 0.15:
        issues.append(f"{blk:.1f} s of black")
        lvl = "fail"
    checks.append(_ck("flash", "Calm picture: no flashing, no black", lvl, "; ".join(issues) or "steady throughout",
                      "no_broll" if nf else None))

    # ending
    if words:
        last = words[-1]
        hold = dur - last["e"]
        issues, lvl = [], "pass"
        fix = None
        if hold < 0.6:      # endings that cut off right on the last word feel clipped
            issues.append(f"only {hold:.2f} s after the last word: it's cut off")
            lvl, fix = "fail", "longer_end"
        if clip.get("_full_words") is not None and not re.search(r"[.?!]$", clip["_full_words"][-1]["w"]):
            issues.append(f"ends mid-sentence (\"{clip['_full_words'][-1]['w']}\")")
            lvl = "warn"
        checks.append(_ck("ending", "Ends on a finished line, with a beat", lvl,
                          "; ".join(issues) or f"{hold:.1f} s beat after the last word", fix))

    # music: there to be felt and moving the story along, never over the words
    mu = clip.get("_music") or {}
    if mu.get("music_stem") and mu.get("voice_stem"):
        upto = mu.get("talk_end")
        v, m = _lufs(Path(mu["voice_stem"]), upto), _lufs(Path(mu["music_stem"]), upto)
        if v is None or m is None:
            checks.append(_ck("music", "Music under the words, never over them", "warn", "couldn't measure the music"))
        else:
            gap, want = v - (m + float(mu.get("music_gain_db") or 0)), float(mu.get("music_gap") or 12)
            lvl, fix, why = "pass", None, f"{gap:.0f} dB under the voice while they talk (aim {want:.0f})"
            if gap < want - 4 or gap < 6:
                lvl, fix, why = "fail", "music_down", f"music only {gap:.0f} dB under the voice: it competes with the words"
            elif gap > want + 5:
                lvl, why = "warn", f"music {gap:.0f} dB under the voice: too quiet to feel"
            checks.append(_ck("music", "Music under the words, never over them", lvl, why, fix))

    return {"file": video.name, "length": round(dur, 2), "checks": checks, **score(checks, footage or {})}


def _longest_run(mask) -> int:
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


# ---------------------------------------------------------------- the score

def ceiling(footage: dict) -> tuple[float, list[str]]:
    """What the footage itself allows, before any edit choices (estimates, from the 2026-12-10 rounds:
    one phone + phone mic + busy wall topped out around 6.5; the studio adds the rest)."""
    c, why = 6.5, ["one phone, phone mic: ~6.5 is the honest top for this footage"]
    if footage.get("look") == "studio":
        c += 1.0
        why = ["studio look (+1.0)"]
    if footage.get("voice") == "mv7":
        c += 0.4
        why.append("MV7+ voice (+0.4)")
    # what was recorded, not what this clip used: a short told in one steady look isn't worth less for it
    if footage.get("cameras", 0) >= 2 or 2 in (footage.get("angles") or []):
        c += 0.4
        why.append("two cameras (+0.4)")
    if c > 6.5:
        why.insert(0, f"studio footage: top ~{min(c, 8.5):.1f} before the moment itself")
    return min(c, 8.5), why


def score(checks: list[dict], footage: dict) -> dict:
    top, why = ceiling(footage)
    lost = sum(PENALTY[c["level"]] for c in checks)
    est = max(1.0, math.floor((top - lost) * 2 + 1e-9) / 2)   # to the half point below: never rounded up past the top
    held = [c for c in checks if c["level"] == "fail" and c["id"] in BLOCKING]
    return {"score": est, "ceiling": top, "ceiling_why": why, "lost": round(lost, 1),
            "passed": all(c["level"] != "fail" for c in checks), "hold_back": bool(held),
            "score_note": "estimate: measured checks + what this footage allows; a machine can't feel the moment"}


# ---------------------------------------------------------------- fixing

def fixes_for(report: dict) -> list[str]:
    return [c["fix"] for c in report["checks"] if c["level"] == "fail" and c.get("fix")] + \
           [c["fix"] for c in report["checks"] if c["level"] == "warn" and c.get("fix") in ("wider", "warmup", "steady_captions")]


def apply_fixes(clip: dict, fixes: list[str], words: list[dict], sentences: list[dict] | None) -> tuple[dict, list[str]]:
    """A changed plan for a re-render, and what was changed (in plain words). Only changes the edit,
    never the speaker's words: it may start a line later or leave a line out, never rewrite one."""
    c = json.loads(json.dumps({k: v for k, v in clip.items() if not k.startswith("_")}))
    done = []
    pieces = c.get("pieces") or [[c["start"], c["end"]]]
    order = ["skip_first_line", "warmup"]     # a new first line may itself open on "And": then trim that too
    fixes = sorted(dict.fromkeys(fixes), key=lambda f: order.index(f) if f in order else -1)
    if "skip_first_line" in fixes and "warmup" not in fixes:
        fixes.append("warmup")
    for fx in fixes:
        if fx == "wider":
            if float(c.get("emph_zoom") or 9) <= 1.05:
                if c.get("emphasis"):
                    c["emphasis"] = []
                    done.append("dropped the held tighter frame")
                continue
            c["emph_zoom"] = 1.05
            c["push"] = 0.02
            done.append("framed wider (no tight close-up)")
        elif fx == "headroom":
            c["headroom"] = round(float(c.get("headroom") or 0.055) + 0.04, 3)
            done.append("more room above the head")
        elif fx == "steady_captions":
            if c.get("cap_min_page"):
                continue
            c["cap_min_page"] = 0.5
            done.append("joined caption pages that flashed by too fast")
        elif fx == "hook_lower":
            c["hook_y"] = int(c.get("hook_y") or 1150) + 70
            done.append("moved the headline lower, off the speaker's face")
        elif fx == "narrow_captions":
            c["cap_chars"] = max(12, int(c.get("cap_chars") or 19) - 4)
            done.append("shorter caption lines")
        elif fx == "longer_end":
            if c.get("end_hold") or float(c.get("end_beat") or 0.8) >= 1.2:     # the plan's own ending is kept
                continue
            c["end_beat"] = 1.2
            done.append("held longer after the last word, so it lands")
        elif fx == "music_down":
            c["music_db"] = float(c.get("music_db") or 0) - 3
            done.append("turned the music down 3 dB, under the words")
        elif fx == "no_broll" and c.get("broll"):
            c["broll"] = []
            done.append("took out the cutaways that flashed")
        elif fx in ("warmup", "skip_first_line"):
            a, b = pieces[0]
            inside = [w for w in words if a <= (w["s"] + w["e"]) / 2 <= b]
            if not inside:
                continue
            if fx == "warmup":
                lead = 0
                while lead < len(inside) - 1 and re.sub(r"[^a-z']", "", inside[lead]["w"].lower()) in WARMUP:
                    lead += 1
                if not lead:
                    continue
                nxt = inside[lead]["s"] - 0.04
                why = f"started after the warm-up word \"{' '.join(w['w'] for w in inside[:lead])}\""
            else:
                ends = [w for w in inside if re.search(r"[.?!]$", w["w"])]
                later = [w for w in inside if ends and w["s"] > ends[0]["e"]]
                if later and _needs_before(later[:8]):
                    # the next line leans on this one ("And this is my studio." -> "I basically built it
                    # out"): opening on it would leave a stranger asking what. Keep the line.
                    c["keep_opening"] = True        # the check then warns instead of holding the short back
                    done.append(f"kept the opening line although the speaker looks away: the next line "
                                f"(\"{' '.join(w['w'] for w in later[:6])}...\") needs it")
                    continue
                nxt = later[0]["s"] - 0.05 if later else None
                why = "started on the next line (the speaker was looking away at the start)"
            if nxt is not None and b - nxt > 1.0:
                pieces[0] = [round(nxt, 2), b]
                done.append(why)
            elif len(pieces) > 1:
                pieces = pieces[1:]
                done.append("left out the opening line" if fx == "skip_first_line" else why)
    if "pieces" in c or pieces != [[c.get("start"), c.get("end")]]:
        c["pieces"] = pieces
        c["start"], c["end"] = pieces[0][0], pieces[-1][1]
    return c, done


BACK_REF = {"it", "this", "that", "these", "those", "them", "there", "he", "she", "they", "him", "her", "and",
            "but", "so", "then", "also", "too"}


def _needs_before(words: list[dict]) -> bool:
    """Does this line lean on the one before it (starts with "and/but/so", or points back with it/this/that)?"""
    line = []
    for w in words:                                 # that line only, not the one after it
        line.append(w)
        if re.search(r"[.?!]$", w["w"]):
            break
    ws = [re.sub(r"[^a-z']", "", w["w"].lower()) for w in line]
    return bool(ws) and (ws[0] in BACK_REF or any(w in BACK_REF - {"and", "but", "so", "then", "also", "too"}
                                                  for w in ws[1:]))


def fix_loudness(video: Path, work: Path, target: float = -14.0) -> None:
    """Re-level to -14 LUFS with true peaks safely under -1 dBTP (AAC encoding adds ~0.5 dB to peaks)."""
    from .media import run
    L = loudness(video)
    if L["I"] is None:
        return
    tmp = work / "relevel.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-c:v", "copy",
         "-af", f"volume={target - L['I']:.2f}dB,alimiter=limit=0.8:attack=2:release=50:level=0,aresample=48000",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)])
    tmp.replace(video)


def refused(clip: dict, words: list[dict], sentences: list[dict] | None, name: str, log=print) -> dict | None:
    """A short whose cuts change what was said isn't made: held back, with the reason, before any rendering."""
    from .plancheck import short_halves
    bad = short_halves(clip, words, sentences)
    if not bad:
        return None
    for b in bad:
        log(f"    held back: {name}: not made, {b}")
    return {"title": clip.get("title", ""), "file": f"{name}.mp4", "start": clip.get("start", 0), "end": clip.get("end", 0),
            "length": 0, "held_back": True, "not_made": True,
            "quality": {"score": 0, "passed": False, "hold_back": True, "lost": 0, "fixed": [],
                        "ceiling_why": ["it wasn't made"],
                        "checks": [_ck("own_words", "Only what was really said", "fail", b) for b in bad]}}


def checked_render(render, clip: dict, words: list[dict], sentences: list[dict] | None, out_dir: Path,
                   log=print, max_rerenders: int = 2) -> dict:
    """Render a short, check it, fix and re-render what can be fixed (up to max_rerenders times), and hold
    back what still isn't the bar. render(clip) -> result dict (with "_qa": {"ass", "words", "cdir"})."""
    import shutil
    plan = dict(clip)
    history, best, prev_fails, prev_fx = [], None, None, None
    for attempt in range(max_rerenders + 1):
        res = render(plan)
        qa = res.pop("_qa", {})
        video = out_dir / res["file"]
        keep = Path(qa.get("cdir") or out_dir)
        rep = check(video, Path(qa["ass"]).read_text() if qa.get("ass") else None, qa.get("words"),
                    {**plan, "_full_words": qa.get("plan_words"), "_music": qa}, res)
        if any(c["id"] == "audio" and c.get("fix") == "loudness" for c in rep["checks"]):
            fix_loudness(video, Path(qa.get("cdir") or out_dir))
            history.append("re-levelled the sound to -14 LUFS")
            rep = check(video, Path(qa["ass"]).read_text() if qa.get("ass") else None, qa.get("words"),
                        {**plan, "_full_words": qa.get("plan_words"), "_music": qa}, res)
        # keep every attempt: a fix can make something else worse, and the best one wins
        saved = [keep / f"attempt{attempt}{Path(f).suffix}" for f in (res["file"], res.get("thumbnail") or "")]
        shutil.copy2(video, saved[0])
        if res.get("thumbnail") and (out_dir / res["thumbnail"]).exists():
            shutil.copy2(out_dir / res["thumbnail"], saved[1])
        rank = (not rep["hold_back"], rep["score"], -attempt * 0.001)
        if best is None or rank > best[0]:
            best = (rank, attempt, res, rep, saved, list(history))
        fx = [f for f in fixes_for(rep) if f != "loudness"]
        fails = sorted(c["id"] for c in rep["checks"] if c["level"] != "pass")
        if history and best[1] != attempt and (prev_fails == fails or (fx and fx == prev_fx)):
            log(f"    quality check {attempt + 1}: {rep['score']}/10 (estimate): no better, stopping")
            break                     # the fix changed nothing that matters: don't spend another render
        prev_fails, prev_fx = fails, fx
        log(f"    quality check {attempt + 1}: {rep['score']}/10 (estimate)"
            + (f", fixing: {', '.join(fx)}" if fx and attempt < max_rerenders else ""))
        if not fx or attempt == max_rerenders:
            break
        new, changed = apply_fixes(plan, fx, words, sentences)
        if not changed:
            break
        history += changed
        plan = new
    _, b_att, b_res, b_rep, b_saved, b_hist = best
    if b_att != attempt:     # a later fix made it worse: put the best version back
        shutil.copy2(b_saved[0], out_dir / b_res["file"])
        if b_res.get("thumbnail") and b_saved[1].exists():
            shutil.copy2(b_saved[1], out_dir / b_res["thumbnail"])
        log(f"    kept attempt {b_att + 1} ({b_rep['score']}/10): the later fixes didn't help")
        res, rep, history = b_res, b_rep, b_hist
    rep["fixed"] = list(dict.fromkeys(history))
    res["quality"] = rep
    if rep["hold_back"]:
        held = out_dir / "Held back by the quality check"
        held.mkdir(exist_ok=True)
        for f in (res["file"], res.get("thumbnail")):
            if f and (out_dir / f).exists():
                (out_dir / f).replace(held / f)
        res["held_back"] = True
        for c in rep["checks"]:
            if c["level"] == "fail":
                log(f"    held back: {c['label']}: {c['detail']}")
    return res


# ---------------------------------------------------------------- the READ ME

ICON = {"pass": "✓", "warn": "!", "fail": "✗"}


def readme_section(name: str, res: dict) -> str:
    q = res["quality"]
    lines = [f"### {name}", "",
             f"**Score: {q['score']:g}/10** (estimate). " +
             ("**Not made**: a cut would change what was said." if res.get("not_made") else
              "**Held back** (not your bar yet, it's in *Held back by the quality check*)." if res.get("held_back")
              else "Passed the quality check." if q["passed"] else "Made it through with the notes below."), ""]
    for c in q["checks"]:
        lines.append(f"- {ICON[c['level']]} {c['label']}: {c['detail']}")
    if q.get("fixed"):
        lines += ["", "Fixed automatically before you saw it: " + "; ".join(q["fixed"]) + "."]
    lines += ["", f"Why not higher: {'; '.join(q['ceiling_why'])}"
              + (f"; checks cost {q['lost']:g}." if q["lost"] else "."), ""]
    return "\n".join(lines)


EP_MARK = "<!-- the full episode -->"


def readme_episode(out_dir: Path, lost: list[dict]) -> None:
    """The episode's own lines at the end of READ ME FIRST.md: any word that was said but got cut out by mistake."""
    path = next((p for p in (out_dir / "QUALITY CHECK.md", out_dir / "READ ME FIRST.md") if p.exists()), out_dir / "READ ME FIRST.md")
    text = path.read_text(errors="ignore").split(EP_MARK)[0].rstrip() if path.exists() else \
        "<!-- made by the clip engine's quality check -->"
    maybe = [x for x in lost if not x.get("word", True)]
    lost = [x for x in lost if x.get("word", True)]
    said = ["✓ No words lost: the finished cut was held against the recording."] if not lost else \
        ["✗ **Words may be missing.** Clear voice was cut out of the episode near:"] + \
        [f"  - \"{x['near']}\" (at {int(x['at'] // 60)}:{x['at'] % 60:04.1f} in the recording)" for x in lost]
    said += [f"- A sound was cut out near \"{x['near']}\" (at {int(x['at'] // 60)}:{x['at'] % 60:04.1f} in the recording): "
             "probably a chair or a bump, not a word." for x in maybe]
    path.write_text(text + f"\n\n{EP_MARK}\n## The full episode\n\n" + "\n".join(said) + "\n")


def write_readme(out_dir: Path, results: list[dict], title: str = "") -> Path:
    """READ ME FIRST.md for the shorts folder. Never overwrites a READ ME someone wrote by hand:
    then it writes QUALITY CHECK.md beside it."""
    path = out_dir / "READ ME FIRST.md"
    marker = "<!-- made by the clip engine's quality check -->"
    if path.exists() and marker not in path.read_text(errors="ignore"):
        path = out_dir / "QUALITY CHECK.md"
    ok = [r for r in results if r.get("quality") and not r.get("held_back")]
    held = [r for r in results if r.get("held_back")]
    lines = [marker, f"# Shorts{(' - ' + title) if title else ''}: quality check", "",
             f"{len(ok)} short(s) ready for you to watch" + (f", {len(held)} held back." if held else ".") +
             " Nothing has been posted.", "",
             "Every short was checked against your bar before you saw it: your strongest line in the first 2 seconds, "
             "looking at you from the first frame, no odd close-ups or cut-off heads, captions that fit and stay off "
             "your face, -14 LUFS even sound, the full show badge in the corner, no flashing, and a length that fits. "
             "Anything that failed was fixed and re-rendered automatically, or held back.", "",
             "**About the scores:** they're honest estimates on your scale (10 = your mind is blown, it just works). "
             "The checks are measured on the finished file. Whether a moment moves you can't be measured, so the score "
             "also caps at what the footage allows.", "",
             "| Short | Score (estimate) | Status |", "|---|---|---|"]
    framing = [r for r in held if {c["id"] for c in r["quality"]["checks"] if c["level"] == "fail"}
               & {"close_up", "cut_off", "badge_on_face"}]
    if framing and len(framing) == len(held):
        lines[-3:-3] = ["**Why shorts were held back:** the camera is too close in this recording (the face fills too much "
                        "of a vertical frame, so the badge and captions land on it). An edit can't zoom out past what the "
                        "camera saw. Fix for next time: camera back so you're seen from mid-chest up with space above the head.", ""]
    for r in results:
        q = r.get("quality")
        if not q:
            continue
        st = "held back" if r.get("held_back") else "ready" if q["passed"] else "ready, with notes"
        lines.append(f"| {Path(r['file']).stem} | {q['score']:g} | {st} |")
    lines.append("")
    for r in results:
        if r.get("quality"):
            lines.append(readme_section(Path(r["file"]).stem, r))
    path.write_text("\n".join(lines))
    return path


# ---------------------------------------------------------------- command line

def main(argv=None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    vids = []
    for a in args:
        p = Path(a)
        vids += sorted(p.glob("*.mp4")) if p.is_dir() else [p]
    results = []
    for v in vids:
        sidecar = v.with_suffix(".ass")
        rep = check(v, sidecar.read_text() if sidecar.exists() else None)
        results.append({"file": v.name, "quality": rep})
        print(f"{v.name}: {rep['score']:g}/10 (estimate)")
        for c in rep["checks"]:
            print(f"   {ICON[c['level']]} {c['label']}: {c['detail']}")
    print(json.dumps([{"file": r["file"], "score": r["quality"]["score"]} for r in results]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
