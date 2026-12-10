"""The episode thumbnail, made by itself: his best face frame on the right, big Anton words on
cream on the left, the PBA badge and show name underneath. 1280x720 PNG.

    python -m clipengine.thumbnail <camera video> --clips <Clips folder> [--words "One week." "Everything changed."]
                                    [--out <Episode>/Episode/thumbnail.png] [--at 163.2]

Words come from --words, else publish-plan.json / episode.json "thumbnail" (a list of lines: the first
is black, the rest orange), else the episode's title_lines. Keep it to 2-5 short words a line; the
thumbnail should add to the title, not repeat it.

The frame: faces found by YuNet in candidate moments (his emphasis lines and good bits first, then
the whole video), scored on face size, being centred and upright, sharpness and an open,
expressive mouth, never in the first or last seconds.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .brand import BLACK, CREAM, RED
from .media import probe

W, H = 1280, 720
FONTS = Path(__file__).resolve().parent.parent / "fonts"
BADGE = Path(__file__).resolve().parent / "assets" / "pba-badge.png"
SHOW = "PASTOR BUILDS APPS"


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


def score_frame(img: Image.Image) -> tuple[float, tuple | None]:
    """(score, face box in fractions) for one candidate frame."""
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
    mouth_w = np.linalg.norm(lm[3] - lm[4]) / max(1, fw)          # wide = smile / talking big
    gray = cv2.cvtColor(a[int(max(0, y)):int(y + fh), int(max(0, x)):int(x + fw)], cv2.COLOR_BGR2GRAY)
    sharp = min(1.0, cv2.Laplacian(gray, cv2.CV_64F).var() / 300) if gray.size else 0
    size = min(1.0, fh / h / 0.35)
    s = conf * (0.35 * size + 0.25 * sharp + 0.2 * eyes_level + 0.2 * min(1, mouth_w / 0.45))
    return float(s), (float(x / w), float(y / h), float(fw / w), float(fh / h))


def best_moment(video: Path, candidates: list[float], log=print) -> tuple[float, tuple]:
    dur = probe(video).duration
    cands = [t for t in candidates if 3 < t < dur - 3] or list(np.linspace(5, dur - 5, 24))
    best = (-1.0, cands[0], None)
    for t in cands:
        for dt in (0.0, 0.4, 0.8):
            s, box = score_frame(_frame(video, t + dt, 960))
            if box and s > best[0]:
                best = (s, t + dt, box)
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
    anton = FONTS / "Anton-Regular.ttf"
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
    oswald = FONTS / "Oswald-Variable.ttf"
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


def candidates(clips: Path) -> list[float]:
    """His emphasis lines and good bits first (source-video seconds)."""
    out = []
    try:
        t = json.loads((clips / "transcript.json").read_text())
        by = {s["id"]: s for s in t["sentences"]}
        ep = json.loads((clips / "episode.json").read_text()) if (clips / "episode.json").exists() else {}
        for i in ep.get("emphasis", []):
            if i in by:
                s = by[i]
                out += [s["s"] + 0.4, (s["s"] + s["e"]) / 2]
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
