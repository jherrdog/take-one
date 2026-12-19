"""Journey packs: the real story of how an episode's build happened, dropped into the edit by itself.

Each episode can have a journey pack, made before he records:

    <Episode>/Journey/journey.json      (same file as project files podcast/episodes/<id>/journey.json)
    <Episode>/Journey/screens/*.png     remade screenshots, mockups, maps (1920x1080 or any size)

journey.json:
    {"episode": "ep-studio", "title": "...", "steps": [
       {"n": 1, "id": "map", "act": "The ask", "date": "Dec 7", "label": "THE ASK",
        "highlight": true,                      # one of the 6-8 beats to tell on camera
        "question": ["his real message, verbatim", ...],
        "answer": "Claude's real reply, trimmed with …",
        "decision": "the action point, one sentence",
        "talk": "prompt for him, [brackets] for his own story",
        "cue": "words he is likely to say about this step",
        "screens": ["screens/01-map-chat.png", "screens/02-map-roommap.png"],
        "status": "waiting"                     # optional: a step that hasn't happened yet
       }, ...]}

After he records, the episode maker matches every step to the line where he talks about it
(cue + label + question + decision against the transcript, in story order, so step 5 never
lands before step 4), and cuts to that step's screens while his voice carries on:

  * chat screens ("-chat" in the name, or a step with question/answer and no screens) are
    animated from the real words: his messages type in, Claude's reply pops in after a beat;
  * every other screen whips in and slowly pushes in;
  * the step's decision slides up at the end as THE CALL bar, so the action point lands.

Steps that are "waiting", or that he never mentions, are skipped. Screen recordings of the build
(broll.py) win over journey screens when both want the same moment.

    python -m clipengine.journey <journey.json> --clips <Clips>              # preview the matches
    python -m clipengine.journey <journey.json> --clips <Clips> --render     # also render the inserts
    python -m clipengine.journey <journey.json> --sample <out.mp4>           # render every step back to back
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .brand import BLACK, CREAM, RED, FONTS_DIR, DISPLAY_FILE
from .broll import tokens, _vec, _cos
from .media import concat_line, fmt_tc
from .render import _encode_args

FPS = 30
W, H = 1920, 1080
DARK = (20, 20, 20)
GREY = (142, 136, 128)
PER_SCREEN = (3.2, 6.5)     # seconds a screen stays up (min, max)
MATCH_MIN = 0.17            # how alike a line must be to a step to cut to it
MIN_FACE = 4.0              # at least this much of his face between two journey inserts


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


ORANGE, CREAM_RGB, BLACK_RGB = _rgb(RED), _rgb(CREAM), _rgb(BLACK)


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for p in (FONTS_DIR / name, Path("/usr/share/fonts/opentype/inter") / name):
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


ANTON = lambda s: _font(DISPLAY_FILE.name, s)            # noqa: E731  (the studio's headline font)
INTER = lambda s: _font("Inter-SemiBold.otf", s)         # noqa: E731
INTER_B = lambda s: _font("Inter-Bold.otf", s)           # noqa: E731


# ---------- the pack ----------

def load_pack(path: Path) -> dict:
    path = Path(path)
    pack = json.loads(path.read_text())
    root = path.parent
    for i, st in enumerate(pack.get("steps", [])):
        st.setdefault("n", i + 1)
        st.setdefault("id", f"step{i + 1}")
        q = st.get("question") or []
        st["question"] = [q] if isinstance(q, str) else list(q)
        st["_screens"] = [root / s for s in st.get("screens", []) if (root / s).exists()]
    pack["_root"] = str(root)
    return pack


def find_pack(video: Path, clips: Path, plan: dict) -> Path | None:
    """The episode's journey pack: episode.json's "journey", else a Journey folder next to Clips/Raw."""
    named = plan.get("journey")
    if named:
        p = Path(str(named)).expanduser()
        if not p.is_absolute():
            p = clips / p
        return p.resolve() if p.exists() else None
    # the episode folder's Journey: Clips and the camera file can sit a few levels down
    # (<Episode>/Raw/<take>/camera.mov, <Episode>/Clips/<take>/, <Episode>/Raw/<take>/Clips/)
    seen = set()
    for base in (clips, Path(video).resolve().parent):
        for d in [base, *list(Path(base).resolve().parents)[:3]]:
            j = d / "Journey" / "journey.json"
            if j not in seen and j.exists():
                return j.resolve()          # one spelling of the path (macOS: /var is /private/var)
            seen.add(j)
    # in the cloud: the project's copy, by episode id (episode.json "episode": "ep1")
    eid = plan.get("episode") or plan.get("episode_id")
    if eid:
        j = Path("/mnt/project-files/podcast/episodes") / str(eid) / "journey.json"
        if j.exists():
            return j
    return None


def _step_bag(st: dict) -> dict[str, float]:
    bag: dict[str, float] = {}
    parts = [(st.get("cue", ""), 1.0), (st.get("label", ""), 1.0), (st.get("decision", ""), 0.6),
             (" ".join(st.get("question", [])), 0.6), (re.sub(r"\[[^\]]*\]", " ", st.get("talk", "")), 0.35)]
    for text, wt in parts:
        for tok in tokens(text):
            bag[tok] = bag.get(tok, 0) + wt
    return bag


# ---------- matching steps to what he says ----------

def match(pack: dict, sents: list[dict], drop: set[int] = frozenset()) -> list[dict]:
    """[{step, sentence, end_sentence, score, why}] in story order; one line per step at most."""
    steps = [s for s in pack.get("steps", []) if s.get("status") != "waiting"]
    usable = [s for s in sents if s["id"] not in drop]
    if not steps or not usable:
        return []
    bags = [_step_bag(s) for s in steps]
    docs = [set(tokens(s["text"])) for s in usable] + [set(b) for b in bags]
    df: dict[str, int] = {}
    for d in docs:
        for k in d:
            df[k] = df.get(k, 0) + 1
    n = len(docs)
    idf = {k: math.log(1 + n / c) for k, c in df.items()}
    sv = [_vec(b, idf) for b in bags]
    # each line with a little of its neighbours, so "and that's when it said..." still finds its step
    lv, own = [], []
    for i, s in enumerate(usable):
        bag: dict[str, float] = {}
        for j, wt in ((i - 1, 0.35), (i, 1.0), (i + 1, 0.35)):
            if 0 <= j < len(usable):
                for tok in tokens(usable[j]["text"]):
                    bag[tok] = bag.get(tok, 0) + wt
        lv.append(_vec(bag, idf))
        own.append(set(tokens(s["text"])))
    S = np.zeros((len(steps), len(usable)))
    shared_at: dict[tuple[int, int], list[str]] = {}
    for a in range(len(steps)):
        for b in range(len(usable)):
            sc, shared = _cos(sv[a], lv[b])
            sh_own = [k for k in shared if k in own[b]]
            if len(sh_own) >= 2 or (len(sh_own) == 1 and idf.get(sh_own[0], 0) > 2.2 and sc > 0.25):
                S[a, b] = sc
                shared_at[(a, b)] = sh_own
    # best increasing assignment (steps in order, lines in order, each used once)
    A, B = S.shape
    gain = np.where(S >= MATCH_MIN, S, 0.0)
    dp = np.zeros((A + 1, B + 1))
    take = np.zeros((A + 1, B + 1), dtype=np.int8)
    for a in range(A - 1, -1, -1):
        for b in range(B - 1, -1, -1):
            opts = (dp[a + 1, b], dp[a, b + 1], gain[a, b] + dp[a + 1, b + 1] if gain[a, b] > 0 else -1)
            k = int(np.argmax(opts))
            dp[a, b], take[a, b] = opts[k], k
    out, out_b, a, b = [], [], 0, 0
    while a < A and b < B:
        k = take[a, b]
        if k == 2:
            b0 = b
            st = steps[a]
            # he often names the step a line before the detail that matched best: start there
            prev_b = out_b[-1] if out_b else -1
            while b - 1 > prev_b and S[a, b - 1] >= 0.7 * S[a, b] and S[a, b - 1] >= MATCH_MIN * 0.8 and b0 - b < 2:
                b -= 1
            # a step with several screens can hold over the next line or two if they stay on it
            end = b
            need = len(st["_screens"]) or 1
            while end + 1 < B and end - b + 1 < need and S[a, end + 1] >= MATCH_MIN * 0.6:
                end += 1
            end = max(end, b0)
            out.append({"step": st, "sentence": usable[b]["id"], "end_sentence": usable[end]["id"],
                        "score": round(float(S[a, b0]), 3),
                        "why": "shared words: " + ", ".join(sorted(shared_at.get((a, b0), [])))})
            out_b.append(end)
            a, b = a + 1, end + 1
        elif k == 0:
            a += 1
        else:
            b += 1
    return out


def plan_inserts(pack: dict, sents: list[dict], drop: set[int], to_edit, clips: Path,
                 busy: list[tuple[float, float]] = (), log=print) -> list[dict]:
    """Journey inserts in edit time: [{s, e, step, label, sentence, end_sentence, score}];
    writes Clips/journey-inserts.json for review. `busy` = edit-time spans already taken."""
    by_id = {s["id"]: s for s in sents}
    out = []
    for m in match(pack, sents, drop):
        st = m["step"]
        a, b = by_id[m["sentence"]], by_id[m["end_sentence"]]
        s, e = to_edit(a["s"]), to_edit(b["e"])
        if s is None or e is None:
            continue
        k = max(1, len(st["_screens"]) or 1)
        want = float(np.clip(e - s + 0.4, PER_SCREEN[0] * k, PER_SCREEN[1] * k))
        s = s + 0.2
        e = s + want
        if any(not (e <= x0 or s >= x1) for x0, x1 in busy):
            log(f"  journey step {st['n']} {st.get('label')}: a screen recording already plays there, skipped")
            continue
        if out and s - out[-1]["e"] < MIN_FACE:
            if s - out[-1]["e"] <= 1.5:                  # right behind the last: run on, like a montage
                s = out[-1]["e"]
                e = max(e, s + PER_SCREEN[0] * k)
            else:                                        # too little face between: shorten the last one
                out[-1]["e"] = max(out[-1]["s"] + PER_SCREEN[0], s - MIN_FACE)
                if s - out[-1]["e"] < MIN_FACE - 0.01:
                    continue
        s, e = round(s * FPS) / FPS, round(e * FPS) / FPS
        out.append({"s": s, "e": e, "step": st, "label": st.get("label") or "THE BUILD",
                    "sentence": m["sentence"], "end_sentence": m["end_sentence"], "score": m["score"],
                    "why": m["why"], "kind": "journey"})
    review = [{"step": i["step"]["n"], "id": i["step"]["id"], "label": i["label"],
               "at": fmt_tc(i["s"]), "length": round(i["e"] - i["s"], 1), "sentence": i["sentence"],
               "says": " ".join(by_id[j]["text"] for j in range(i["sentence"], i["end_sentence"] + 1) if j in by_id),
               "screens": [p.name for p in i["step"]["_screens"]], "score": i["score"], "why": i["why"]}
              for i in out]
    skipped = [{"step": s["n"], "label": s.get("label"), "why": "waiting" if s.get("status") == "waiting"
                else "not mentioned"} for s in pack.get("steps", [])
               if s["n"] not in {i["step"]["n"] for i in out}]
    (clips / "journey-inserts.json").write_text(json.dumps({"episode": pack.get("episode"), "inserts": review,
                                                            "skipped": skipped}, indent=1))
    log(f"journey: {len(out)} of {len(pack.get('steps', []))} steps placed" +
        "".join(f"\n  {fmt_tc(i['s'])} step {i['step']['n']:>2} {i['label']:<22} <- S{i['sentence']:04d} "
                f"({i['score']})" for i in out))
    return out


# ---------- drawing ----------

def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def _header(img: Image.Image, label: str, date: str, t: float) -> None:
    d = ImageDraw.Draw(img)
    f = ANTON(54)
    p = _ease(t / 0.35)
    x = int(-500 + (96 + 500) * p)
    d.text((x, 64), label.upper(), font=f, fill=ORANGE)
    if date:
        lw = d.textlength(label.upper() + "  ", font=f)
        g = tuple(int(DARK[i] + (GREY[i] - DARK[i]) * _ease((t - 0.2) / 0.3)) for i in range(3))
        d.text((x + lw, 64), date.upper(), font=f, fill=g)
    badge = _badge(112)
    if badge is not None:
        img.paste(badge, (W - 96 - badge.width, 40), badge)
    else:
        fl = ANTON(82)
        pw = d.textlength("PB", font=fl)
        aw = d.textlength("A", font=fl)
        x0 = W - 96 - pw - aw
        d.text((x0, 46), "PB", font=fl, fill=CREAM_RGB)
        d.text((x0 + pw, 46), "A", font=fl, fill=ORANGE)


from .brand import BADGE as BADGE_PATH, HOST_SHORT
_BADGES: dict = {}


def _badge(size: int):
    """The studio's badge (studio.json "badge", or a drawn monogram), cached per size."""
    if size not in _BADGES:
        try:
            _BADGES[size] = Image.open(BADGE_PATH).convert("RGBA").resize((size, size), Image.LANCZOS)
        except OSError:
            _BADGES[size] = None
    return _BADGES[size]


def _wrap(text: str, font, width: int, draw) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        tryl = (cur + " " + w).strip()
        if draw.textlength(tryl, font=font) <= width or not cur:
            cur = tryl
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _bubble(img, x, y, w_max, lines_all, shown_chars, font, fg, bg, align_right, alpha=1.0, dy=0, lh=50, pad=(38, 26)):
    """Draw one chat bubble; returns its height. shown_chars < total types the text on."""
    d = ImageDraw.Draw(img)
    tw = max(d.textlength(l, font=font) for l in lines_all) if lines_all else 0
    bw, bh = int(tw + 2 * pad[0]), int(len(lines_all) * lh + 2 * pad[1] - (lh - font.size) + 4)
    bx = x + w_max - bw if align_right else x
    by = y + dy
    if alpha < 1:
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rounded_rectangle((bx, by, bx + bw, by + bh), radius=34, fill=(*bg, int(255 * alpha)))
        img.alpha_composite(layer) if img.mode == "RGBA" else img.paste(layer, (0, 0), layer)
    else:
        d.rounded_rectangle((bx, by, bx + bw, by + bh), radius=34, fill=bg)
    left = shown_chars
    for i, l in enumerate(lines_all):
        if left <= 0:
            break
        part = l[:left]
        left -= len(l) + 1
        col = fg if alpha >= 1 else tuple(int(bg[k] + (fg[k] - bg[k]) * alpha) for k in range(3))
        d.text((bx + pad[0], by + pad[1] + i * lh), part, font=font, fill=col)
    return bh


class ChatScene:
    """His messages type in, then Claude's reply pops in, on the show's dark chat card."""

    def __init__(self, step: dict):
        self.step = step
        self.label = step.get("label") or "THE ASK"
        self.date = step.get("date", "")
        probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        self.f = INTER(40)
        self.fn = INTER_B(26)
        qs = [q for q in step.get("question", []) if q.strip()][:3]
        self.qs = [_wrap(q if len(q) <= 230 else q[:227].rsplit(" ", 1)[0] + " …", self.f, 1160, probe) for q in qs]
        ans = (step.get("answer") or "").strip()
        if len(ans) > 260:
            ans = ans[:257].rsplit(" ", 1)[0] + " …"
        self.ans = _wrap(ans, self.f, 1160, probe) if ans else []
        # timeline: header 0-0.4, each question slides in and types, then a pause, dots, answer
        t = 0.35
        self.q_times = []
        for q in self.qs:
            n = sum(len(l) + 1 for l in q)
            dur = float(np.clip(n / 55.0, 0.6, 1.8))
            self.q_times.append((t, t + dur, n))
            t += dur + 0.25
        self.dots = (t, t + 0.55)
        self.a_at = t + 0.55 if self.ans else None
        self.done = (self.a_at or t) + 0.4

    def frame(self, t: float) -> Image.Image:
        img = Image.new("RGB", (W, H), DARK)
        _header(img, self.label, self.date, t)
        d = ImageDraw.Draw(img)
        # lay out from the bottom up so the newest message sits where the eye is
        blocks = []
        for q, (t0, t1, n) in zip(self.qs, self.q_times):
            if t < t0:
                continue
            p = _ease((t - t0) / 0.25)
            shown = int(n * min(1.0, (t - t0) / max(0.01, t1 - t0)))
            blocks.append(("q", q, shown, p))
        if self.ans and self.a_at is not None:
            if self.dots[0] <= t < self.a_at:
                blocks.append(("dots", None, 0, _ease((t - self.dots[0]) / 0.2)))
            elif t >= self.a_at:
                blocks.append(("a", self.ans, 10 ** 6, _ease((t - self.a_at) / 0.22)))
        lh = 50
        heights = []
        for kind, lines, _, _ in blocks:
            if kind == "dots":
                heights.append(96)
            else:
                heights.append(len(lines) * lh + 52 - (lh - self.f.size) + 4 + 44)
        total = sum(heights) + 18 * max(0, len(blocks) - 1)
        y = max(200, (H + 150 - total) // 2)
        prev = None
        for (kind, lines, shown, p), hgt in zip(blocks, heights):
            dy = int((1 - p) * 40)
            if kind == "q":
                if prev != "q":
                    d.text((W - 96 - d.textlength(HOST_SHORT.upper(), font=self.fn) - 6, y + dy), HOST_SHORT.upper(), font=self.fn,
                           fill=tuple(int(DARK[k] + (GREY[k] - DARK[k]) * p) for k in range(3)))
                    y += 44
                else:
                    hgt -= 44
                bh = _bubble(img, 96, y, W - 192, lines, shown, self.f, BLACK_RGB, ORANGE, True, p, dy)
                y += bh + 18
            elif kind == "dots":
                d.text((96, y + dy), "CLAUDE", font=self.fn, fill=tuple(int(DARK[k] + (230 - DARK[k]) * p) for k in range(3)))
                bx, by = 96, y + 44 + dy
                d.rounded_rectangle((bx, by, bx + 150, by + 52), radius=26, fill=(242, 238, 230))
                for i in range(3):
                    ph = (t * 3 - i * 0.25) % 1.0
                    r = 7 + 3 * math.sin(ph * math.pi)
                    cx = bx + 42 + i * 33
                    d.ellipse((cx - r, by + 26 - r, cx + r, by + 26 + r), fill=(120, 116, 110))
                y += hgt
            else:
                d.text((96, y + dy), "CLAUDE", font=self.fn, fill=(230, 230, 230))
                y += 44
                bh = _bubble(img, 96, y, W - 192, lines, shown, self.f, (24, 24, 24), (242, 238, 230), False, p, dy)
                y += bh + 18
            prev = kind
        return img


class ImageScene:
    """A remade screenshot, mockup or map: whips in, then a slow push-in."""

    def __init__(self, path: Path, step: dict):
        im = Image.open(path).convert("RGB")
        self.full = abs(im.width / im.height - W / H) < 0.02
        if self.full:
            self.im = im.resize((int(W * 1.08), int(H * 1.08)), Image.LANCZOS)
        else:                                  # a phone shot or odd size: framed on the dark card
            box_w, box_h = 1500, 820
            sc = min(box_w / im.width, box_h / im.height)
            self.im = im.resize((max(2, int(im.width * sc * 1.08)), max(2, int(im.height * sc * 1.08))), Image.LANCZOS)
        self.step = step
        self.done = 0.6

    def frame(self, t: float, length: float) -> Image.Image:
        z = 1.0 + 0.06 * min(1.0, t / max(1.0, length))          # 1.00 -> 1.06
        base = Image.new("RGB", (W, H), DARK)
        if self.full:
            cw, ch = int(W * 1.08 / z), int(H * 1.08 / z)
            x0, y0 = (self.im.width - cw) // 2, (self.im.height - ch) // 2
            fr = self.im.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BILINEAR)
            base.paste(fr, (0, 0))
        else:
            _header(base, self.step.get("label") or "", self.step.get("date", ""), 10)
            iw, ih = int(self.im.width / 1.08 * z), int(self.im.height / 1.08 * z)
            fr = self.im.resize((iw, ih), Image.BILINEAR)
            x, y = (W - iw) // 2, 170 + (880 - ih) // 2
            d = ImageDraw.Draw(base)
            d.rounded_rectangle((x + 14, y + 14, x + iw + 14, y + ih + 14), radius=18, fill=(0, 0, 0))
            base.paste(fr, (x, y))
        # whip in from the right over 0.28 s, with a touch of motion blur
        p = _ease(t / 0.28)
        if p < 1:
            off = int((1 - p) * W * 0.55)
            moved = Image.new("RGB", (W, H), DARK)
            moved.paste(base, (off, 0))
            if off > 30:
                moved = moved.filter(ImageFilter.BoxBlur(min(18, off // 40)))
            return moved
        return base


def _call_bar(img: Image.Image, text: str, t: float, t_in: float) -> None:
    """THE CALL: the step's decision slides up as an orange bar."""
    if not text or t < t_in:
        return
    p = _ease((t - t_in) / 0.35)
    d = ImageDraw.Draw(img)
    f = INTER_B(36)
    tag = ANTON(44)
    lines = _wrap(text if len(text) <= 150 else text[:147].rsplit(" ", 1)[0] + " …", f, 1380, d)[:2]
    bh = 54 * len(lines) + 56
    y = int(H - (bh + 36) * p)
    d.rectangle((0, y, W, y + bh + 40), fill=ORANGE)
    d.rectangle((96, y + 26, 96 + 250, y + 26 + 64), fill=BLACK_RGB)
    d.text((96 + 22, y + 30), "THE CALL", font=tag, fill=CREAM_RGB)
    for i, l in enumerate(lines):
        d.text((396, y + 28 + i * 54), l, font=f, fill=BLACK_RGB)


def _scenes(step: dict) -> list:
    out = []
    chat_done = False
    for p in step["_screens"]:
        if "chat" in p.stem.lower() and (step.get("question") or step.get("answer")):
            if not chat_done:
                out.append(ChatScene(step))
                chat_done = True
        else:
            out.append(ImageScene(p, step))
    if not out and (step.get("question") or step.get("answer")):
        out.append(ChatScene(step))
    return out


def render_step(step: dict, length: float, out: Path) -> dict:
    """One journey insert as its own 1920x1080 30 fps clip (no sound: his voice carries on)."""
    scenes = _scenes(step)
    nf = max(1, round(length * FPS))
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", *_encode_args(crf=18), "-an", str(out)], stdin=subprocess.PIPE)
    if not scenes:                      # nothing to show but the decision: a plain card with THE CALL
        scenes = [None]
    # share the time: chat scenes need their typing time, images split the rest
    need = [max(2.4, s.done + 1.2) if isinstance(s, ChatScene) else 2.2 for s in scenes]
    scale = length / sum(need)
    spans = [n * scale for n in need]
    call_text = step.get("decision", "")
    t_call = length - max(1.8, min(3.0, length * 0.38))
    i = 0
    acc = 0.0
    for sc, span in zip(scenes, spans):
        k0, k1 = round(acc * FPS), round((acc + span) * FPS)
        for k in range(k0, min(k1, nf)):
            t = k / FPS - acc
            if sc is None:
                img = Image.new("RGB", (W, H), DARK)
                _header(img, step.get("label") or "", step.get("date", ""), t)
            elif isinstance(sc, ChatScene):
                img = sc.frame(t)
            else:
                img = sc.frame(t, span)
            _call_bar(img, call_text, k / FPS, t_call)
            enc.stdin.write(img.tobytes())
            i += 1
        acc += span
    while i < nf:
        enc.stdin.write(img.tobytes())
        i += 1
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError(f"rendering {out.name} failed")
    return {"scenes": len(scenes), "call": bool(call_text)}


def render_all(inserts: list[dict], out_dir: Path, log=print) -> None:
    """Render every journey insert to out_dir/journey-NN-<id>.mp4 (sets ins["file"], ins["dir"])."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("journey-*.mp4"):
        old.unlink()
    for k, ins in enumerate(inserts, 1):
        st = ins["step"]
        f = out_dir / f"journey-{k:02d}-{re.sub(r'[^a-z0-9]+', '-', str(st['id']).lower())}.mp4"
        ins["render"] = render_step(st, ins["e"] - ins["s"], f)
        ins["file"] = f
        ins["dir"] = out_dir.name
        log(f"  journey insert {k}/{len(inserts)}: step {st['n']} {ins['label']} ({ins['e'] - ins['s']:.1f}s)")


def sample(pack: dict, out: Path, only_highlights: bool = False) -> Path:
    """Every step (or the highlights) back to back: a quick look at the whole pack."""
    work = out.parent / ".journey-sample"
    work.mkdir(parents=True, exist_ok=True)
    parts = []
    for st in pack["steps"]:
        if st.get("status") == "waiting" or (only_highlights and not st.get("highlight")):
            continue
        k = max(1, len(st["_screens"]))
        p = work / f"{st['n']:02d}.mp4"
        render_step(st, min(4.5 * k, 9.0), p)
        parts.append(p)
    lst = work / "list.txt"
    lst.write_text("".join(concat_line(p) for p in parts))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(out)], check=True)
    return out


def add_step(pack_path: Path, label: str, question: list[str] = (), answer: str = "", decision: str = "",
             talk: str = "", cue: str = "", screens: list[str] = (), highlight: bool = False, date: str = "",
             act: str = "", fill: str | None = None, after: str | None = None) -> dict:
    """Add a step to a pack (or fill in a waiting one), keeping story order. Copies screens into screens/."""
    import shutil
    pack_path = Path(pack_path)
    pack_path.parent.mkdir(parents=True, exist_ok=True)
    doc = json.loads(pack_path.read_text()) if pack_path.exists() else {"episode": pack_path.parent.name, "steps": []}
    steps = doc.setdefault("steps", [])
    rel = []
    for sc in screens:
        src = Path(sc).expanduser()
        if src.exists() and src.parent.resolve() != (pack_path.parent / "screens").resolve():
            (pack_path.parent / "screens").mkdir(exist_ok=True)
            shutil.copy2(src, pack_path.parent / "screens" / src.name)
        rel.append(f"screens/{src.name}")
    fields = {k: v for k, v in {"label": label.upper() if label else "", "question": list(question), "answer": answer,
                                 "decision": decision, "talk": talk, "cue": cue, "date": date, "act": act}.items() if v}
    if fill:
        st = next((x for x in steps if x.get("id") == fill), None)
        if st is None:
            raise SystemExit(f"no step with id {fill!r}")
        st.update(fields)
        st["screens"] = list(st.get("screens", [])) + rel
        st.pop("status", None)
        st["highlight"] = st.get("highlight", False) or highlight
    else:
        base = re.sub(r"[^a-z0-9]+", "-", (label or "step").lower()).strip("-") or "step"
        sid, k = base, 2
        while any(x.get("id") == sid for x in steps):
            sid, k = f"{base}-{k}", k + 1
        st = {"id": sid, "act": act, "date": date, "label": "", "highlight": highlight, "question": [], "answer": "",
              "decision": "", "talk": "", "cue": "", "screens": rel, **fields}
        at = len(steps)
        if after:
            at = next((i + 1 for i, x in enumerate(steps) if x.get("id") == after), at)
        else:   # before the first waiting step, so the done part of the story stays in order
            at = next((i for i, x in enumerate(steps) if x.get("status") == "waiting"), at)
        steps.insert(at, st)
    for i, x in enumerate(steps, 1):
        x["n"] = i
    pack_path.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    return st


def main(argv=None) -> int:
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "add":
        ap = argparse.ArgumentParser(prog="clipengine.journey add", description="Add a step to a journey pack")
        ap.add_argument("pack")
        ap.add_argument("--label", default="")
        ap.add_argument("--question", action="append", default=[], help="his message, verbatim (repeatable)")
        ap.add_argument("--answer", default="")
        ap.add_argument("--decision", default="")
        ap.add_argument("--talk", default="")
        ap.add_argument("--cue", default="")
        ap.add_argument("--date", default="")
        ap.add_argument("--act", default="")
        ap.add_argument("--screen", action="append", default=[])
        ap.add_argument("--highlight", action="store_true")
        ap.add_argument("--fill", help="id of a waiting step to fill in")
        ap.add_argument("--after", help="id of the step this one comes after")
        a = ap.parse_args(argv[1:])
        st = add_step(Path(a.pack), a.label, a.question, a.answer, a.decision, a.talk, a.cue, a.screen, a.highlight,
                      a.date, a.act, a.fill, a.after)
        print(json.dumps(st, indent=1, ensure_ascii=False))
        return 0
    ap = argparse.ArgumentParser(prog="clipengine.journey", description="Match and render an episode's journey pack")
    ap.add_argument("pack", help="journey.json")
    ap.add_argument("--clips", help="the episode's Clips folder (transcript.json): preview where each step lands")
    ap.add_argument("--render", action="store_true", help="also render each matched insert to Clips/journey/")
    ap.add_argument("--sample", help="render every step back to back to this mp4")
    ap.add_argument("--highlights", action="store_true", help="with --sample: only the highlight steps")
    args = ap.parse_args(argv)
    pack = load_pack(Path(args.pack))
    if args.sample:
        print(sample(pack, Path(args.sample), args.highlights))
    if args.clips:
        clips = Path(args.clips)
        tr = json.loads((clips / "transcript.json").read_text())
        ins = plan_inserts(pack, tr["sentences"], set(), lambda t: t, clips)
        if args.render:
            render_all(ins, clips / "journey")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
