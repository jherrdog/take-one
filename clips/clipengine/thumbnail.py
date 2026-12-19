"""The episode thumbnail, made by itself: his best face frame on the right, big Anton words on
cream on the left, the show badge and show name underneath. 1280x720 PNG.

    python -m clipengine.thumbnail <camera video> --clips <Clips folder> [--words "One week." "Everything changed."]
                                    [--out <Episode>/Episode/thumbnail.png] [--at 163.2]

Words come from --words, else publish-plan.json / episode.json "thumbnail" (a list of lines: the first
is black, the rest orange), else the episode's title_lines. Keep it to 2-5 short words a line; the
thumbnail should add to the title, not repeat it.

The frame: faces found by YuNet in candidate moments (his emphasis lines and good bits first, then
the whole video), taken in the pauses between words (never mid-word), scored on face size, sharpness, being level and
facing us, and a smile; a mouth caught wide open scores low. Never in the first or last seconds.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .brand import BLACK, CREAM, RED, BADGE, SHOW_NAME as SHOW, DISPLAY_FILE, BODY_FILE
from .media import probe

W, H = 1280, 720
FONTS = Path(__file__).resolve().parent.parent / "fonts"


def _frame(video: Path, t: float, width: int | None = None) -> Image.Image:
    vf = ["-vf", f"scale={width}:-2"] if width else []
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                          *vf, "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    from io import BytesIO
    return Image.open(BytesIO(raw)).convert("RGB")


def _yunet(w: int, h: int):
    import cv2
    from .reframe import YUNET
    if not YUNET.exists() or not hasattr(cv2, "FaceDetectorYN"):
        return None
    return cv2.FaceDetectorYN.create(str(YUNET), "", (w, h), 0.6)


def _mouth_open(gray, lm, fw, fh, x0, y0) -> float:
    """0 = closed, 1 = wide open mid-word. An open mouth shows a dark gap between the lips:
    compare the darkest rows between the mouth corners with the cheeks beside them."""
    (rx, ry), (lx, ly) = lm[3], lm[4]
    cx0, cx1 = int(min(rx, lx) - x0), int(max(rx, lx) - x0)
    cy = int((ry + ly) / 2 - y0)
    half = max(2, int(fh * 0.07))
    inner = gray[max(0, cy - half):cy + half * 2, max(0, cx0 + (cx1 - cx0) // 4):max(1, cx1 - (cx1 - cx0) // 4)]
    cheek = gray[max(0, cy - half * 3):max(1, cy - half), max(0, cx0):max(1, cx1)]
    if inner.size < 8 or cheek.size < 8:
        return 0.0
    dark = float(np.percentile(inner, 15))
    skin = float(np.median(cheek))
    return float(min(1.0, max(0.0, (skin - dark) / max(1.0, skin) - 0.25) / 0.45))


def score_frame(img: Image.Image, detail: dict | None = None) -> tuple[float, tuple | None]:
    """(score, face box in fractions) for one candidate frame. Big, sharp, level, looking at us,
    a smile or a resting mouth; a mouth caught wide open mid-word scores low (it reads as odd)."""
    import cv2
    a = np.asarray(img)[:, :, ::-1].copy()
    h, w = a.shape[:2]
    det = _yunet(w, h)
    if det is None:
        return 0.0, None
    _, faces = det.detect(a)
    if faces is None or not len(faces):
        return 0.0, None
    f = max(faces, key=lambda r: r[2] * r[3])
    x, y, fw, fh, conf = f[0], f[1], f[2], f[3], f[-1]
    lm = f[4:14].reshape(5, 2)           # right eye, left eye, nose, right mouth, left mouth
    eyes_level = 1 - min(1, abs(lm[0][1] - lm[1][1]) / max(1, fh) * 4)
    eye_mid = (lm[0] + lm[1]) / 2
    facing = 1 - min(1, abs(lm[2][0] - eye_mid[0]) / max(1, fw) * 5)     # nose under the eyes
    mouth_w = np.linalg.norm(lm[3] - lm[4]) / max(1, fw)
    smile = min(1.0, max(0.0, (mouth_w - 0.36) / 0.12))                  # corners pulled wide
    x0, y0 = int(max(0, x)), int(max(0, y))
    gray = cv2.cvtColor(a[y0:int(y + fh), x0:int(x + fw)], cv2.COLOR_BGR2GRAY)
    sharp = min(1.0, cv2.Laplacian(gray, cv2.CV_64F).var() / 300) if gray.size else 0
    size = min(1.0, fh / h / 0.35)
    open_ = _mouth_open(gray, lm, fw, fh, x0, y0) if gray.size else 0.0
    s = conf * (0.3 * size + 0.2 * sharp + 0.15 * eyes_level + 0.15 * facing + 0.2 * smile)
    s *= 1 - 0.6 * open_
    if detail is not None:
        detail.update(size=size, sharp=sharp, level=eyes_level, facing=facing, smile=smile, open=open_)
    return float(s), (float(x / w), float(y / h), float(fw / w), float(fh / h))


def best_moment(video: Path, candidates: list[float], log=print) -> tuple[float, tuple]:
    dur = probe(video).duration
    cands = [t for t in candidates if 3 < t < dur - 3] or list(np.linspace(5, dur - 5, 24))
    best = (-1.0, cands[0], None)
    for t in cands:
        s, box = score_frame(_frame(video, t, 960))
        if box and s > best[0]:
            best = (s, t, box)
    log(f"  thumbnail frame: {best[1]:.1f}s (score {best[0]:.2f})")
    return best[1], best[2]


def _fit(draw, text, max_w, size, font_path):
    while size > 40:
        f = ImageFont.truetype(str(font_path), size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 4
    return ImageFont.truetype(str(font_path), size)


def render(video: Path, t: float, box: tuple | None, lines: list[str], out: Path) -> Path:
    img = _frame(video, t)
    iw, ih = img.size
    # right panel 633x720 cut around the face, head in the upper third
    pw = 633
    scale = H / ih
    if box:
        fx, fy, fw, fh = box
        target_h = 0.42 * H                  # face ~42% of the height
        scale = max(H / ih, target_h / (fh * ih))
    img = img.resize((int(iw * scale), int(ih * scale)), Image.LANCZOS)
    iw, ih = img.size
    cx = (box[0] + box[2] / 2) * iw if box else iw / 2
    cy = (box[1] + box[3] / 2) * ih if box else ih * 0.4
    left = int(min(max(0, cx - pw / 2), iw - pw))
    top = int(min(max(0, cy - H * 0.40), ih - H))
    photo = img.crop((left, top, left + pw, top + H))

    canvas = Image.new("RGB", (W, H), CREAM)
    canvas.paste(photo, (W - pw, 0))
    fade = Image.new("L", (90, H))
    for x in range(90):
        ImageDraw.Draw(fade).line([(x, 0), (x, H)], fill=int(255 * (1 - x / 90)))
    canvas.paste(Image.new("RGB", (90, H), CREAM), (W - pw, 0), fade)

    d = ImageDraw.Draw(canvas)
    anton = DISPLAY_FILE
    max_w = W - pw - 56 - 24
    # wrap each line so the words stay big: line 1 black, the rest orange
    rows = []
    for i, line in enumerate(lines[:3]):
        words, cur = line.upper().split(), ""
        big = 150 if i == 0 else 126
        for w in words:
            trial = (cur + " " + w).strip()
            if cur and _fit(d, trial, max_w, big, anton).size < big * 0.8:
                rows.append((cur, i))
                cur = w
            else:
                cur = trial
        rows.append((cur, i))
    rows = rows[:5]
    fonts = [_fit(d, t, max_w, 150 if i == 0 else 126, anton) for t, i in rows]
    heights = [d.textbbox((0, 0), t, font=f)[3] - d.textbbox((0, 0), t, font=f)[1] for (t, _), f in zip(rows, fonts)]
    gap = 14
    total = sum(heights) + gap * (len(rows) - 1)
    y = max(50, int((H - 150 - total) / 2))
    for (t, i), f, hgt in zip(rows, fonts, heights):
        top = d.textbbox((0, 0), t, font=f)[1]
        d.text((56, y - top), t, font=f, fill=BLACK if i == 0 else RED)
        y += hgt + gap
    if BADGE.exists():
        b = Image.open(BADGE).convert("RGBA").resize((64, 64), Image.LANCZOS)
        canvas.paste(b, (58, H - 58 - 64), b)
    oswald = BODY_FILE
    f = ImageFont.truetype(str(oswald if oswald.exists() else anton), 34)
    try:
        f.set_variation_by_name("Bold")
    except Exception:
        pass
    d.text((58 + 64 + 16, H - 58 - 32 - 22), SHOW, font=f, fill=BLACK)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


def words_for(clips: Path) -> list[str]:
    for name in ("publish-plan.json", "episode.json"):
        for p in (clips / name, clips.parent / "Publish" / name):
            if p.exists():
                v = json.loads(p.read_text()).get("thumbnail")
                if v:
                    return [v] if isinstance(v, str) else list(v)
    ep = clips / "episode.json"
    if ep.exists():
        e = json.loads(ep.read_text())
        return e.get("title_lines") or [e.get("title", "")]
    return [SHOW]


def _pauses(words: list[dict], a: float, b: float) -> list[float]:
    """Moments in [a, b] where he isn't mid-word: the gaps between words (mouth at rest) and the
    beat after a sentence ends (the expression still on his face)."""
    out = []
    ws = [w for w in words if a - 1 <= w["s"] <= b + 1]
    for w0, w1 in zip(ws, ws[1:]):
        gap = w1["s"] - w0["e"]
        if gap >= 0.12 and a <= w0["e"] <= b:
            out.append(w0["e"] + min(gap / 2, 0.35))
    return out


def candidates(clips: Path) -> list[float]:
    """Source-video seconds to try: pauses inside his emphasis lines first, then pauses across the
    whole talk (spread out), so there's always a choice that isn't mid-word."""
    out: list[float] = []
    try:
        t = json.loads((clips / "transcript.json").read_text())
        words = t.get("words") or []
        by = {s["id"]: s for s in t["sentences"]}
        ep = json.loads((clips / "episode.json").read_text()) if (clips / "episode.json").exists() else {}
        dropped = set(ep.get("drop_sentences", []))
        for i in ep.get("emphasis", []):
            if i in by:
                s = by[i]
                out += _pauses(words, s["s"], s["e"] + 0.6) or [s["e"] + 0.15]
        if words:
            spread = [p for s in t["sentences"] if s["id"] not in dropped
                      for p in _pauses(words, s["s"], s["e"] + 0.6)]
            step = max(1, len(spread) // 30)
            out += spread[::step]
    except Exception:
        pass
    return out


def make(video: Path, clips: Path, out: Path, words: list[str] | None = None, at: float | None = None,
         log=print) -> Path:
    lines = words or words_for(clips)
    if at is None:
        at, box = best_moment(video, candidates(clips), log)
    else:
        box = score_frame(_frame(video, at, 960))[1]
    return render(video, at, box, lines, out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.thumbnail", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--clips", required=True)
    ap.add_argument("--out")
    ap.add_argument("--words", nargs="+")
    ap.add_argument("--at", type=float)
    a = ap.parse_args(argv)
    clips = Path(a.clips)
    out = Path(a.out) if a.out else clips.parent / "Episode" / "thumbnail.png"
    p = make(Path(a.video), clips, out, a.words, a.at)
    print(f"wrote {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
