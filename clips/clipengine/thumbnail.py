"""The episode thumbnail, made by itself as a STORY (the host, 2026-12-18: "show the problem, give the solution,
tell the story"): his best real frame, full bleed, at most 3 huge outlined words, one in the accent colour;
or a split when the plan gives {"problem": "DAY 1", "answer": "DAY 171"}: the problem side grey and serious,
the answer side warm and smiling. It measures itself (thumbnail.json next to it) and the publish kit shows
the checks. 1280x720 PNG. "thumbnail_style": "classic" in the plan gives the older cream-panel layout.

    python -m clipengine.thumbnail <camera video> --clips <Clips folder> [--words "One week." "Everything changed."]
                                    [--out <Episode>/Episode/thumbnail.png] [--at 163.2]

Words come from --words, else publish-plan.json / episode.json "thumbnail" ("HERETIC?", or
{"problem": "...", "answer": "..."}), else the episode's title_lines. At most 3 words in all; the thumbnail
adds to the title, never repeats it.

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
from PIL import Image, ImageDraw, ImageFont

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


def _eyes_open(gray, lm, fw) -> float:
    """0 = shut or drooping lids, 1 = open. An open eye has a dark iris beside white in the same rows; a lid is
    one even tone. Taken from the more closed of the two eyes, against the skin just below it."""
    vals = []
    for ex, ey in lm[:2]:
        p = gray[max(0, int(ey - fw * .055)):int(ey + fw * .055) + 1, max(0, int(ex - fw * .11)):int(ex + fw * .11) + 1]
        skin = gray[max(0, int(ey + fw * .2)):int(ey + fw * .3) + 1, max(0, int(ex - fw * .1)):int(ex + fw * .1) + 1]
        if p.size < 12 or skin.size < 4:
            return 0.5
        rows = p.astype(float).max(1) - p.astype(float).min(1)
        vals.append(float(np.median(rows)) / max(1.0, float(np.median(skin))))
    return float(min(1.0, max(0.0, (min(vals) - 0.36) / 0.16)))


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
    s *= 1 - 0.6 * open_ * (1 - 0.8 * max(0.0, smile - 0.5) * 2)      # a wide grin shows teeth: that's not mid-word
    eyes = _eyes_open(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), lm, fw)
    s *= 0.35 + 0.65 * eyes                  # half-shut eyes are the most common bad thumbnail
    if detail is not None:
        detail.update(eyes=eyes, size=size, sharp=sharp, level=eyes_level, facing=facing, smile=smile, open=open_)
    return float(s), (float(x / w), float(y / h), float(fw / w), float(fh / h))


def best_moment(video: Path, candidates: list[float], log=print, mood: str = "smile",
                avoid: float | None = None) -> tuple[float, tuple]:
    """The best frame. mood "smile" (the answer: warm, open) or "serious" (the problem: no smile, still
    big, sharp and facing us, mouth closed)."""
    dur = probe(video).duration
    cands = [t for t in candidates if 3 < t < dur - 3] or list(np.linspace(5, dur - 5, 24))
    best = (-1.0, cands[0], None)
    for t in cands:
        d: dict = {}
        s, box = score_frame(_frame(video, t, 960), d)
        if box and mood == "serious":     # no smile at all, and not the answer's moment
            s = (0.3 * d["size"] + 0.2 * d["sharp"] + 0.2 * d["facing"] + 0.3 * (1 - d["smile"])) * (1 - 0.7 * d["open"]) * (0.35 + 0.65 * d["eyes"])
            if d["smile"] > 0.35 or (avoid is not None and abs(t - avoid) < 8):
                s *= 0.3
        if box and s > best[0]:
            best = (s, t, box)
    log(f"  thumbnail frame ({mood}): {best[1]:.1f}s (score {best[0]:.2f})")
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


# ---------------------------------------------------------------- the story thumbnail (default)
# The host, 2026-12-18: "tell a story: grab the main theme, show the problem, give the solution". The recipe
# the best thumbnails share (MrBeast's team and the top podcast channels, see knowledge/): one idea a viewer
# reads in a glance on a phone. At most 3 words, huge, white with a heavy outline, one word in the show's
# accent colour; a big, sharp, real face; one clear contrast (problem -> answer, before -> after, or a
# question the face answers). No show name bar, no paragraph, nothing small.
MAX_WORDS = 3


def spec_for(words) -> dict:
    """A plan's "thumbnail" -> {"words": [...]} or {"problem": "...", "answer": "..."} (the split)."""
    if isinstance(words, dict):
        if words.get("problem") and words.get("answer"):
            return {"problem": str(words["problem"]), "answer": str(words["answer"])}
        words = words.get("words") or ""
    if isinstance(words, (list, tuple)):
        words = " ".join(str(w) for w in words)
    return {"words": str(words or "").split()}


def word_count(spec: dict) -> int:
    if "problem" in spec:
        return len(spec["problem"].split()) + len(spec["answer"].split())
    return len(spec["words"])


def _cover(img: Image.Image, box: tuple | None, w: int, h: int, face_h: float, cx_at: float, cy_at: float = 0.42):
    """Crop/scale img to w x h with the face face_h of the height, its centre at (cx_at, cy_at)."""
    iw, ih = img.size
    scale = max(w / iw, h / ih)
    if box:
        scale = max(scale, face_h * h / (box[3] * ih))
    img = img.resize((max(w, int(iw * scale)), max(h, int(ih * scale))), Image.LANCZOS)
    iw, ih = img.size
    fx = (box[0] + box[2] / 2) * iw if box else iw / 2
    fy = (box[1] + box[3] / 2) * ih if box else ih * 0.4
    left = int(min(max(0, fx - cx_at * w), iw - w))
    top = int(min(max(0, fy - cy_at * h), ih - h))
    return img.crop((left, top, left + w, top + h))


ACCENT_GROW = 1.6       # how much bigger than the first line a short last line may get


def _words_block(d, text: str, accent_last: bool, max_w: int, max_h: int, x: int, y: int, accent=None) -> tuple:
    """Draw up to 2 lines of huge outlined words; returns (bbox, cap height px)."""
    from PIL import ImageColor
    words = text.upper().split()
    # every way of breaking up to three words into lines: the one whose letters come out biggest wins
    ways = [[text.upper()]] if len(words) > 3 else [[" ".join(words)]]
    if 2 <= len(words) <= 3:
        ways += [[" ".join(words[:k]), " ".join(words[k:])] for k in range(1, len(words))]
    if len(words) == 3:
        ways.append(words)
    best = None
    for way in ways:
        size = 320
        while size > 60:
            f = ImageFont.truetype(str(DISPLAY_FILE), size)
            hs = [d.textbbox((0, 0), ln, font=f) for ln in way]
            if max(b[2] - b[0] for b in hs) <= max_w and sum(b[3] - b[1] for b in hs) + 18 * (len(way) - 1) <= max_h:
                break
            size -= 8
        if best is None or size > best[0]:
            best = (size, way, f)
    size, lines, f = best
    # the accent line is the word that sells it: when it's the shorter one, it grows toward the other's width
    fonts = [f] * len(lines)
    if accent_last and len(lines) == 2:
        box = lambda ln, ft: d.textbbox((0, 0), ln, font=ft)                            # noqa: E731
        width, first = (box(lines[0], f)[2] - box(lines[0], f)[0]), (box(lines[0], f)[3] - box(lines[0], f)[1])
        big = size
        while big + 8 <= size * ACCENT_GROW:
            b = box(lines[1], ImageFont.truetype(str(DISPLAY_FILE), big + 8))
            if b[2] - b[0] > width or first + 18 + b[3] - b[1] > max_h:
                break
            big += 8
        fonts[1] = ImageFont.truetype(str(DISPLAY_FILE), big)
    stroke = max(6, size // 18)
    cy, top_all, cap = y, None, 0
    for i, (ln, f) in enumerate(zip(lines, fonts)):
        b = d.textbbox((0, 0), ln, font=f)
        fill = (accent or RED) if (accent_last and i == len(lines) - 1) else "#FFFFFF"
        d.text((x - b[0] + 6, cy - b[1] + 8), ln, font=f, fill="#000000")              # drop shadow
        d.text((x - b[0], cy - b[1]), ln, font=f, fill=fill, stroke_width=stroke, stroke_fill="#000000")
        top_all = cy if top_all is None else top_all
        cap = max(cap, b[3] - b[1])
        cy += b[3] - b[1] + 18
    return (x, top_all, x + max_w, cy), cap, ImageColor.getrgb(fill if isinstance(fill, str) else "#FFFFFF")


FACE_SHARE = 0.58       # the face's share of a one-idea thumbnail's height
FACE_CLOSE = 0.76       # the closest a plan's "thumbnail_face" may ask for


def face_place(share: float) -> tuple[float, float, float]:
    """(share, x, y): a closer face sits a little lower and further right, so the words keep their side."""
    share = float(min(FACE_CLOSE, max(0.4, share)))
    return share, 0.70 + (share - 0.52) * 0.18, 0.42 + (share - 0.52) * 0.36


FILL = 0.6              # how much of a shadow across the cheek a thumbnail lifts (0 = none, 1 = all of it)


def fill_light(img: Image.Image, box: tuple | None, much: float = FILL) -> Image.Image:
    """A soft fill light on the face: a broad shadow across the cheek (a mic arm's, often) reads as a bruise at
    phone size, so it's lifted part of the way to the rest of the skin. Broad light only: no feature moves, no
    line is smoothed. box: the face in this picture (left, top, width, height, 0-1)."""
    if not box or much <= 0:
        return img
    import cv2
    W0, H0 = img.size
    x0, y0, fw, fh = box[0] * W0, box[1] * H0, box[2] * W0, box[3] * H0
    a = np.asarray(img.convert("RGB")).astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    yy, xx = np.mgrid[0:H0, 0:W0]
    oval = ((xx - (x0 + fw / 2)) / (fw * 0.5)) ** 2 + ((yy - (y0 + fh * 0.58)) / (fh * 0.42)) ** 2
    skin = ((r > g * 1.08) & (g > b * 0.95) & (r > b * 1.2) & (luma > 45) & (oval < 1)).astype(np.float32)

    def soft(x, k):
        return cv2.GaussianBlur(x, (0, 0), fw * k)
    weight = soft(skin, 0.05)
    broad = soft(luma * skin, 0.05) / np.maximum(weight, 1e-3)       # the light on the skin, without its detail
    if (skin > 0).sum() < 200:
        return img
    level = float(np.median(luma[skin > 0]))
    want = np.clip(level * 0.94 / np.maximum(broad, 1), 1.0, 1.6)       # only what's darker than the rest of the face
    edge = np.clip((1 - oval) / 0.35, 0, 1)
    gain = 1 + (want - 1) * much * np.clip(weight * 1.4, 0, 1) * edge
    gain = soft(gain.astype(np.float32), 0.03)
    return Image.fromarray(np.clip(a * gain[..., None], 0, 255).astype(np.uint8))


def render_story(video: Path, frames: dict, spec: dict, out: Path) -> dict:
    """frames: {"smile": (t, box), "serious": (t, box)}. Writes out (PNG) and returns its measurements."""
    from PIL import ImageEnhance
    meta = {"words": word_count(spec), "layout": "split" if "problem" in spec else "single"}
    if "problem" in spec:
        half = W // 2
        a = _cover(_frame(video, frames["serious"][0]), frames["serious"][1], half + 40, H, 0.40, 0.5, 0.64)
        a = ImageEnhance.Brightness(ImageEnhance.Color(a).enhance(0.25)).enhance(0.78)     # the problem: grey
        b = _cover(_frame(video, frames["smile"][0]), frames["smile"][1], half + 40, H, 0.40, 0.5, 0.64)
        b = ImageEnhance.Contrast(ImageEnhance.Color(b).enhance(1.25)).enhance(1.08)       # the answer: alive
        canvas = Image.new("RGB", (W, H))
        canvas.paste(a.crop((20, 0, half + 20, H)), (0, 0))
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon([(half + 40, 0), (W, 0), (W, H), (half - 40, H)], fill=255)
        right = Image.new("RGB", (W, H))
        right.paste(b.crop((20, 0, half + 20, H)), (half, 0))
        canvas.paste(right, (0, 0), mask)
        d = ImageDraw.Draw(canvas)
        d.line([(half + 40, 0), (half - 40, H)], fill="#FFFFFF", width=10)
        b1, c1, _ = _words_block(d, spec["problem"], False, half - 90, int(H * 0.26), 40, 30)
        b2, c2, _ = _words_block(d, spec["answer"], True, half - 90, int(H * 0.26), half + 60, 30)
        meta["text_px"] = min(c1, c2)
        boxes = [frames["serious"][1], frames["smile"][1]]
    else:
        t, box = frames["smile"]
        canvas = _cover(fill_light(_frame(video, t), box, spec.get("fill", FILL)), box, W, H,
                        *face_place(spec.get("face") or FACE_SHARE))
        canvas = ImageEnhance.Contrast(ImageEnhance.Color(canvas).enhance(1.15)).enhance(1.06)
        shade = Image.new("L", (W, H))
        sd = ImageDraw.Draw(shade)
        for x in range(int(W * 0.6)):
            sd.line([(x, 0), (x, H)], fill=int(150 * (1 - x / (W * 0.6)) ** 1.4))
        canvas.paste(Image.new("RGB", (W, H), "#000000"), (0, 0), shade)                     # text side darker
        d = ImageDraw.Draw(canvas)
        _, cap, _ = _words_block(d, " ".join(spec["words"]), len(spec["words"]) > 1, int(W * 0.47), int(H * 0.74), 48, 44)
        meta["text_px"] = cap
        boxes = [box]
    if BADGE.exists():
        bd = Image.open(BADGE).convert("RGBA").resize((72, 72), Image.LANCZOS)
        canvas.paste(bd, (40, H - 40 - 72), bd)
    meta["faces"] = sum(1 for bx in boxes if bx)
    small = canvas.resize((168, 94), Image.LANCZOS).convert("L")                             # a phone's list view
    meta["glance_contrast"] = round(float(np.asarray(small, dtype=float).std()), 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    return meta


def check(meta: dict, words_text: str = "") -> list[dict]:
    """The thumbnail's own quality checks (estimates of what makes one read in a glance)."""
    out = []
    def ck(name, ok, detail, must=True):
        out.append({"name": name, "ok": bool(ok), "detail": detail, "must": must})
    n = meta.get("words", 0)
    ck("Thumbnail: 3 words or fewer", 0 < n <= MAX_WORDS, f"{n} word(s)" + ("" if n <= MAX_WORDS else
       ": one idea in a glance; put the rest in the title"))
    ck("Thumbnail: words big enough for a phone", meta.get("text_px", 0) >= 0.14 * H,
       f"letters {meta.get('text_px', 0)} px tall of {H} (want 14%+)")
    ck("Thumbnail: a real face, big", meta.get("faces", 0) >= 1, "face found" if meta.get("faces") else
       "no face found in the chosen frame(s)")
    ck("Thumbnail: reads at phone size", meta.get("glance_contrast", 0) >= 45,
       f"contrast {meta.get('glance_contrast', 0)} at 168x94 (want 45+)", must=False)
    if meta.get("layout") == "single" and n:
        ck("Thumbnail: tells a story (problem -> answer)", True, "one idea + the face; a \"problem\"/\"answer\" "
           "split tells the before/after in one look", must=False)
    return out


def words_for(clips: Path) -> list[str]:
    for name in ("publish-plan.json", "episode.json"):
        for p in (clips / name, clips.parent / "Publish" / name):
            if p.exists():
                v = json.loads(p.read_text()).get("thumbnail")
                if v:
                    return [v] if isinstance(v, str) else list(v)
    # no planned thumbnail words: the title, cut to the story recipe's 3 words (a line of title_lines that
    # already fits, else the title's first 3 words), so an unplanned thumbnail still reads on a phone
    ep = clips / "episode.json"
    if ep.exists():
        e = json.loads(ep.read_text())
        fits = [ln for ln in e.get("title_lines") or [] if 0 < len(str(ln).split()) <= MAX_WORDS]
        if fits:
            return [fits[-1]]
        title = str(e.get("title") or "").split()
        if title:
            return [" ".join(title[:MAX_WORDS])]
    return [" ".join(SHOW.split()[:MAX_WORDS])]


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


def make(video: Path, clips: Path, out: Path, words=None, at: float | None = None, log=print,
         style: str = "story") -> Path:
    """style "story" (default: the recipe above) or "classic" (the earlier cream panel with words)."""
    lines = words or words_for(clips)
    cands = candidates(clips)
    ep = json.loads((clips / "episode.json").read_text()) if (clips / "episode.json").exists() else {}
    at = at if at is not None else ep.get("thumbnail_at")        # the plan may name the moment, or just the mood
    if at is None:
        at, box = best_moment(video, cands, log, mood=ep.get("thumbnail_mood") or "smile")
    else:
        box = score_frame(_frame(video, at, 960))[1]
    if style == "classic":
        return render(video, at, box, lines if isinstance(lines, list) else [str(lines)], out)
    spec = spec_for(lines)
    if ep.get("thumbnail_face"):
        spec["face"] = float(ep["thumbnail_face"])
    if ep.get("thumbnail_fill") is not None:
        spec["fill"] = float(ep["thumbnail_fill"])
    frames = {"smile": (at, box)}
    if "problem" in spec:
        frames["serious"] = best_moment(video, cands + list(np.linspace(5, probe(video).duration - 5, 30)), log,
                                        mood="serious", avoid=at)
    meta = render_story(video, frames, spec, out)
    for c in check(meta):
        if not c["ok"]:
            log(f"  thumbnail {'FIX' if c['must'] else 'note'}: {c['name']} ({c['detail']})")
    return out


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
