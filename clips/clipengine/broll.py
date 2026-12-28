"""Screen-recording cut-ins: show the build while he talks about it.

Record the build beforehand (Take One, or any screen recording), talking out loud as you go.
Then, when the episode maker cuts the talking-head episode, every time he talks about a
moment of that build the picture cuts to it: the slow stretches fast-forward (typing, code
streaming, waiting), the moment itself plays at normal speed with a push-in on the part of the
screen that changed, and his voice carries on underneath without a break.

    python -m clipengine.broll <screen recordings or take folders...> --clips <Clips> [--plan episode.json]

prints the cut-ins it would make (and writes Clips/screen-inserts.json) without rendering the
episode. `python -m clipengine.episode` does all of this by itself when it finds screen
recordings: in the episode's `Screen` folder (next to `Raw` and `Clips`), in `--screen`, or in
episode.json's "screen": {"sources": [...]}.

How a screen moment is matched to what he says on camera:
  1. what he said while recording the screen (transcribed, like the episode),
  2. the words on the screen (OCR with tesseract, when it's installed),
  3. what is happening on screen: big changes (an app opening, a page appearing), the moment
     things settle after a burst of activity, and his ✅ Good bit markers from Take One.
1 and 2 find WHERE in the build he means; 3 finds the exact moment to land on.

episode.json can pin cut-ins by hand (then no automatic ones are added):
  "screen": {"inserts": [{"sentence": 41, "end_sentence": 43, "at": "12:30",
                          "source": "screen.mov", "label": "THE BUG"}]}
`at` is the moment in the screen recording that should play at normal speed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import captions
from .brand import DISPLAY_FONT, BODY_FONT, ass_color, BLACK, CREAM, RED, FONTS_DIR
from .media import extract_audio, file_key, fmt_tc, gray_frames, parse_tc, probe, read_wav, run
from .render import _ass_path, _encode_args

FPS = 30
W, H = 1920, 1080
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".webm"}
ACT_FPS = 2.0            # activity is measured twice a second

MIN_INSERT = 3.0         # shortest cut-in, seconds of the episode
MAX_INSERT = 16.0        # longest
MIN_FACE = 5.0           # at least this much of his face between cut-ins
MAX_SPEED = 10.0         # fastest average fast-forward
MATCH_MIN = 0.16         # how alike the words must be to cut in automatically


# ---------- sources ----------

@dataclass
class Source:
    video: Path
    audio: Path | None = None            # narration, if recorded to its own file (Take One's mic)
    markers: list[dict] = field(default_factory=list)
    name: str = ""


def _markers(csv_path: Path) -> list[dict]:
    if not csv_path.exists():
        return []
    out = []
    with csv_path.open() as f:
        for row in csv.DictReader(f):
            label = (row.get("type") or "").strip().lower()
            try:
                out.append({"t": float(row["seconds"]), "kind": "good" if label == "good bit" else "note"})
            except (KeyError, ValueError):
                pass
    return out


def find_sources(paths: list[str | Path], skip: set[Path] = frozenset()) -> list[Source]:
    """Take One take folders, folders of screen recordings, or video files."""
    out: list[Source] = []
    seen = {Path(p).resolve() for p in skip}

    def add(s: Source):
        if s.video.resolve() not in seen and s.video.exists():
            seen.add(s.video.resolve())
            out.append(s)

    for raw in paths:
        p = Path(str(raw)).expanduser()
        if not p.exists():
            continue
        if p.is_dir() and (p / "take.json").exists():
            info = json.loads((p / "take.json").read_text())
            mic = info.get("micFile")
            add(Source(p / info.get("screenFile", "screen.mov"), p / mic if mic else None,
                       _markers(p / "markers.csv"), info.get("title") or p.name))
        elif p.is_dir():
            for q in sorted(p.iterdir()):
                if q.name.startswith("."):
                    continue
                if q.is_dir():
                    out.extend(find_sources([q], seen))
                    seen.update(s.video.resolve() for s in out)
                elif q.suffix.lower() in VIDEO_EXT:
                    add(Source(q, None, [], q.stem))
        elif p.suffix.lower() in VIDEO_EXT:
            add(Source(p, None, [], p.stem))
    return out


def auto_source_dirs(video: Path, clips: Path) -> list[Path]:
    """Where screen recordings for an episode are looked for without being named."""
    cands = [clips.parent / "Screen", video.parent / "Screen", video.parent.parent / "Screen"]
    out = []
    for c in cands:
        if c.is_dir() and c.resolve() not in [o.resolve() for o in out]:
            out.append(c)
    return out


# ---------- understanding a screen recording ----------

def _activity(video: Path, duration: float) -> tuple[np.ndarray, np.ndarray, list]:
    """Per 0.5 s: fraction of the screen that changed, plus a small frame for later bbox work."""
    frac, boxes, prev = [], [], None
    for _, g in gray_frames(video, 0, duration + 1, ACT_FPS, width=480):
        g = g.astype(np.int16)
        if prev is None:
            frac.append(0.0)
            boxes.append(None)
        else:
            m = np.abs(g - prev) > 14
            frac.append(float(m.mean()))
            if m.any():
                ys, xs = np.nonzero(m)
                boxes.append((xs.min() / g.shape[1], ys.min() / g.shape[0],
                              (xs.max() + 1) / g.shape[1], (ys.max() + 1) / g.shape[0]))
            else:
                boxes.append(None)
        prev = g
    t = np.arange(len(frac)) / ACT_FPS
    return t, np.array(frac, np.float32), boxes


CUE_REVEAL = re.compile(r"\b(works|working|worked|there it is|look at (that|this)|it'?s alive|boom|done|finished|"
                        r"live|nice|perfect|wow|yes)\b", re.I)
CUE_BUG = re.compile(r"\b(error|errors|bug|bugs|broke|broken|crash|crashed|wrong|fail|failed|nothing (showed|shows|happen)|"
                     r"doesn'?t work|didn'?t work|blank)\b", re.I)


def _key_moments(t: np.ndarray, frac: np.ndarray, markers: list[dict], words: list[dict]) -> list[dict]:
    keys = []
    # big changes: an app opens, a page appears, the window switches
    for i in range(1, len(frac) - 1):
        around = np.median(frac[max(0, i - 20):i + 20])
        if frac[i] > max(0.03, 8 * around) and frac[i] >= frac[i - 1] and frac[i] >= frac[i + 1]:
            keys.append({"t": float(t[i]) + 0.25, "kind": "change", "w": 2.5})
    # things settle after a run of activity (code finished streaming, a build finished)
    from .media import movavg
    busy = movavg(frac, int(ACT_FPS * 2)) > 0.0003 if len(frac) else frac > 0
    run_len = 0
    for i in range(len(frac)):
        if busy[i]:
            run_len += 1
            continue
        calm_ahead = not busy[i:i + 3].any() and i + 3 <= len(frac)
        if run_len >= 6 and calm_ahead:
            keys.append({"t": float(t[i]), "kind": "settle", "w": 1.0})
        run_len = 0
    for m in markers:
        if m["kind"] == "good":
            keys.append({"t": float(m["t"]), "kind": "good bit", "w": 3.0})
    # what he said: "there it is", "it's broken"
    for i, w in enumerate(words):
        three = " ".join(x["w"] for x in words[i:i + 3])
        if CUE_REVEAL.match(w["w"].strip(",.!?").lower()) or CUE_REVEAL.match(three.lower()) \
                or CUE_BUG.match(w["w"].strip(",.!?").lower()):
            keys.append({"t": float(w["s"]), "kind": "said", "w": 1.0})
    keys.sort(key=lambda k: k["t"])
    # one key per second, the strongest
    merged = []
    for k in keys:
        if merged and k["t"] - merged[-1]["t"] < 1.0:
            if k["w"] > merged[-1]["w"]:
                merged[-1] = k
        else:
            merged.append(k)
    return merged


def _ocr(video: Path, times: list[float], work: Path) -> list[dict]:
    exe = shutil.which("tesseract")
    if not exe:
        return []
    out = []
    for t in times:
        png = work / f"ocr_{t:08.2f}.png"
        try:
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                 "-vf", "scale='min(2400,iw)':-2,format=gray", str(png)])
            txt = subprocess.run([exe, str(png), "-", "--psm", "11"], capture_output=True, text=True,
                                 timeout=60).stdout
        except Exception:
            continue
        finally:
            png.unlink(missing_ok=True)
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z']{2,}", txt)]
        if words:
            out.append({"t": t, "text": " ".join(words)})
    return out


def _has_speech(wav: Path) -> bool:
    x, sr = read_wav(wav)
    if len(x) < sr:
        return False
    win = sr // 2
    n = len(x) // win
    rms = np.sqrt((x[:n * win].reshape(n, win) ** 2).mean(axis=1))
    return float(np.mean(rms > 0.02)) > 0.05


def index_source(src: Source, work: Path, model: str, log=print) -> dict:
    """Everything the matcher needs about one screen recording, cached."""
    st = src.video.stat()
    snd = file_key(src.audio) if src.audio and src.audio.exists() else ""
    key = hashlib.sha1(f"{src.video.resolve()}|{st.st_size}|{int(st.st_mtime)}|{src.audio}|{snd}|{model}".encode()).hexdigest()[:10]
    cache = work / f"{re.sub(r'[^A-Za-z0-9]+', '-', src.video.stem)[:40]}-{key}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    info = probe(src.video)
    log(f"  screen recording: {src.video.name} ({fmt_tc(info.duration)})")
    t, frac, boxes = _activity(src.video, info.duration)
    words: list[dict] = []
    a_src = src.audio if src.audio and src.audio.exists() else (src.video if info.has_audio else None)
    if a_src is not None:
        wav = work / f"{key}-16k.wav"
        extract_audio(a_src, wav)
        if _has_speech(wav):
            from .transcribe import transcribe
            tj = work / f"{key}-narration.json"
            words = transcribe(wav, tj, model, log=lambda *a, **k: None)["words"]
            log(f"    narration: {len(words)} words")
        wav.unlink(missing_ok=True)
    keys = _key_moments(t, frac, src.markers, words)
    # read the screen at every key moment (a beat after it settles) and every 15 s
    ocr_t = sorted({round(min(info.duration - 0.2, k["t"] + 0.8), 1) for k in keys if k["kind"] != "said"}
                   | {float(x) for x in np.arange(2, info.duration, 15.0)})
    ocr = _ocr(src.video, ocr_t, work)
    if ocr:
        log(f"    screen text: {len(ocr)} frames read")
    data = {"video": str(src.video), "name": src.name or src.video.stem, "duration": info.duration,
            "width": info.width, "height": info.height,
            "frac": [round(float(x), 4) for x in frac], "boxes": boxes, "words": words, "keys": keys, "ocr": ocr}
    cache.write_text(json.dumps(data))
    return data


# ---------- matching what he says to the screen ----------

STOP = set("""a about above after again against all am an and any are aren't as at be because been before being below
between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for from
further had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him himself his how
how's i i'd i'll i'm i've if in into is isn't it it's its itself let's me more most mustn't my myself no nor not of off on
once only or other ought our ours ourselves out over own same shan't she she'd she'll she's should shouldn't so some such
than that that's the their theirs them themselves then there there's these they they'd they'll they're they've this those
through to too under until up very was wasn't we we'd we'll we're we've were weren't what what's when when's where where's
which while who who's whom why why's with won't would wouldn't you you'd you'll you're you've your yours yourself
yourselves okay ok yeah so like just really gonna going get got thing things kind know think want right well actually
little bit lot now one two let see said say says go went also even still back way make made something time um uh""".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 + len(suf) - 1 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z][a-z0-9']+", text.lower()) if w not in STOP and len(w) >= 3]


def _windows(idx: dict, vocab: set[str], span: float = 10.0, step: float = 4.0) -> list[dict]:
    words, ocr = idx["words"], idx["ocr"]
    out = []
    t = 0.0
    while t < idx["duration"] or not out:
        a, b = t, t + span
        said = " ".join(w["w"] for w in words if a <= w["s"] < b)
        seen = [o["text"] for o in ocr if a - 4 <= o["t"] < b]
        bag: dict[str, float] = {}
        for tok in tokens(said):
            bag[tok] = bag.get(tok, 0) + 1.0
        for tok in set(tokens(" ".join(seen))):
            if tok in vocab:  # screen text is noisy: only words he also says on camera count, and only a little
                bag[tok] = bag.get(tok, 0) + 0.35
        out.append({"a": a, "b": min(b, idx["duration"]), "bag": bag, "said": said})
        t += step
        if b >= idx["duration"]:
            break
    return out


def _vec(bag: dict[str, float], idf: dict[str, float]) -> dict[str, float]:
    v = {k: (1 + math.log(c)) * idf.get(k, 0) for k, c in bag.items() if c > 0}
    n = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {k: x / n for k, x in v.items()}


def _cos(a: dict, b: dict) -> tuple[float, list[str]]:
    shared = [k for k in a if k in b]
    return sum(a[k] * b[k] for k in shared), shared


def label_for(text: str) -> str:
    s = text.lower()
    if re.search(r"\b(fix|fixed|fixing|fixes)\b", s):
        return "THE FIX"
    if CUE_BUG.search(s):
        return "THE BUG"
    if re.search(r"\b(works|working|worked|there it is|it'?s alive|finished|done|live|shipped)\b", s):
        return "IT WORKS"
    if re.search(r"\b(first time|ran it|run it|launch|launched|opened|open it|pressed|hit run|clicked)\b", s):
        return "FIRST RUN"
    if re.search(r"\b(asked|ask|prompt|typed|told claude|tell claude|asking)\b", s):
        return "THE ASK"
    return "THE BUILD"


def _group_label(g: list[dict], said: str) -> str:
    labels = [c["label"] for c in g if c["label"] != "THE BUILD"]
    return labels[0] if labels else label_for(said) if label_for(said) != "THE FIX" else "THE BUILD"


REACTIONS = {"THE BUG", "IT WORKS", "FIRST RUN"}


def _anchor(idx: dict, a: float, b: float, said_at: float | None, after: float = -1.0, react: bool = False) -> float:
    """The exact moment to land on: the strongest key moment near where the match is."""
    centre = said_at if said_at is not None else (a + b) / 2
    best, best_s = None, -1e9
    for k in idx["keys"]:
        if a - 4 <= k["t"] <= b + 8 and k["t"] > after + 3.0:
            # narration usually comes just before the thing happens
            d = k["t"] - centre
            if react:   # "there it is", "it's broken": he reacts just after it appears
                s = k["w"] - (abs(d) * 0.2 if -7 <= d <= 0.5 else abs(d) * 0.5)
            else:       # "I'm asking it to...": it happens just after he says it
                s = k["w"] - abs(d) * (0.3 if d >= -6 else 0.6)
            if s > best_s:
                best, best_s = k["t"], s
    if best is None:
        best = min(idx["duration"] - 1.0, centre + 1.0)
    return float(max(0.5, best))


def match(sources: list[dict], sents: list[dict], words: list[dict], drop: set[int],
          edit_len=None) -> list[dict]:
    """Cut-ins for the episode: [{sentence, end_sentence, source, at, label, score, why}]."""
    usable = [s for s in sents if s["id"] not in drop]
    vocab = set()
    for s in usable:
        vocab.update(tokens(s["text"]))
    wins = []
    for si, idx in enumerate(sources):
        for w in _windows(idx, vocab):
            w["src"] = si
            wins.append(w)
    if not wins:
        return []
    # idf over episode sentences and screen windows together
    docs = [set(tokens(s["text"])) for s in usable] + [set(w["bag"]) for w in wins]
    df: dict[str, int] = {}
    for d in docs:
        for k in d:
            df[k] = df.get(k, 0) + 1
    n = len(docs)
    idf = {k: math.log(1 + n / c) for k, c in df.items()}
    for w in wins:
        w["v"] = _vec(w["bag"], idf)

    # every sentence with its neighbours, so a pronoun-heavy line still finds its place
    by_pos = {s["id"]: i for i, s in enumerate(usable)}
    cands = []
    for i, s in enumerate(usable):
        bag: dict[str, float] = {}
        for j, wt in ((i - 1, 0.4), (i, 1.0), (i + 1, 0.4)):
            if 0 <= j < len(usable):
                for tok in tokens(usable[j]["text"]):
                    bag[tok] = bag.get(tok, 0) + wt
        v = _vec(bag, idf)
        own = set(tokens(s["text"]))
        v_own = _vec({k: 1.0 for k in own}, idf)
        opts = []
        for w in wins:
            sc, shared = _cos(v, w["v"])
            shared_own = [k for k in shared if k in own]
            if len(shared_own) >= 2 and sc >= MATCH_MIN * 0.7:
                opts.append((sc, w, shared_own, _cos(v_own, w["v"])[0]))
        opts.sort(key=lambda o: -o[0])
        best = opts[0] if opts else None
        # the line itself (not just its neighbours) has to be about this part of the build
        if best and best[0] >= MATCH_MIN and max(o[3] for o in opts) >= MATCH_MIN:
            cands.append({"sid": s["id"], "opts": opts[:8]})

    # he tells the story in order, so prefer screen moments that move forward (Viterbi over the options)
    if cands:
        def back(w0, w1):
            return 0.12 if w0["src"] == w1["src"] and w1["a"] < w0["a"] - 10 else 0.0
        score = [[o[0] for o in cands[0]["opts"]]]
        prev = [[-1] * len(cands[0]["opts"])]
        for i in range(1, len(cands)):
            row, prow = [], []
            for o in cands[i]["opts"]:
                vals = [score[-1][j] - back(po[1], o[1]) for j, po in enumerate(cands[i - 1]["opts"])]
                j = int(np.argmax(vals))
                row.append(vals[j] + o[0])
                prow.append(j)
            score.append(row)
            prev.append(prow)
        j = int(np.argmax(score[-1]))
        for i in range(len(cands) - 1, -1, -1):
            sc, w, shared, _ = cands[i]["opts"][j]
            cands[i].update(score=sc, win=w, shared=shared)
            j = prev[i][j]
    text_of = {s["id"]: s["text"] for s in sents}
    for c in cands:
        c["label"] = label_for(text_of[c["sid"]])

    # neighbouring sentences that point at the same stretch of screen become one cut-in
    groups: list[list[dict]] = []
    for c in cands:
        g = groups[-1] if groups else None
        span = (edit_len(g[0]["sid"], c["sid"]) if g and edit_len else 0)
        if g and by_pos[c["sid"]] == by_pos[g[-1]["sid"]] + 1 and c["win"]["src"] == g[-1]["win"]["src"] \
                and abs(c["win"]["a"] - g[-1]["win"]["a"]) <= 12 and span <= MAX_INSERT \
                and (c["label"] == g[-1]["label"] or "THE BUILD" in (c["label"], g[-1]["label"])):
            g.append(c)
        else:
            groups.append([c])

    inserts = []
    for g in groups:
        first, last = g[0]["sid"], g[-1]["sid"]
        best = max(g, key=lambda c: c["score"])
        idx = sources[best["win"]["src"]]
        # where in the window the matching words were said
        said_at = None
        hits = [w for w in idx["words"] if best["win"]["a"] <= w["s"] < best["win"]["b"]
                and _stem(re.sub(r"[^a-z0-9']", "", w["w"].lower())) in {k for c in g for k in c["shared"]}]
        if hits:
            said_at = hits[0]["s"]
        label = _group_label(g, best["win"]["said"])
        src_i = best["win"]["src"]
        prev_at = next((x["at"] for x in reversed(inserts) if x["source"] == src_i), -1.0)
        at = _anchor(idx, best["win"]["a"], best["win"]["b"], said_at,
                     prev_at if prev_at > best["win"]["a"] - 8 else -1.0, label in REACTIONS)
        inserts.append({"sentence": first, "end_sentence": last, "source": best["win"]["src"],
                        "at": round(at, 2), "label": label,
                        "score": round(max(c["score"] for c in g), 3),
                        "why": "shared words: " + ", ".join(sorted({k for c in g for k in c["shared"]}))})
    return inserts


# ---------- timing a cut-in ----------

HOLD_SHARE = {"IT WORKS": 0.65, "FIRST RUN": 0.6, "THE BUG": 0.6, "THE FIX": 0.4, "THE ASK": 0.5, "THE BUILD": 0.3}


def time_map(idx: dict, at: float, length: float, share: float = 0.45,
             not_before: float = 0.0) -> tuple[np.ndarray, float, float]:
    """Source time for every output frame, the hold start (output seconds) and the fast-forward speed.

    The last stretch (the moment itself) plays at normal speed. Before it, the lead-up from the
    previous key moment is fast-forwarded, faster through idle stretches than through busy ones."""
    nf = max(1, round(length * FPS))
    hold = float(np.clip(length * share, 2.2, 7.0))
    hold = min(hold, length)
    lead = length - hold
    h0 = max(0.0, at - 0.6)                                   # a beat before the moment
    h0 = min(h0, max(0.0, idx["duration"] - hold - 0.05))
    def straight():
        s0 = max(0.0, min(max(not_before, h0 - lead), idx["duration"] - length - 0.05))
        return s0 + np.arange(nf) / FPS, 0.0, 1.0
    if lead < 0.8 or h0 - not_before < lead * 1.2:            # nothing new to fast-forward through: just play it
        return straight()
    prev = [k["t"] for k in idx["keys"] if not_before <= k["t"] < h0 - 1.5 and k["kind"] != "said"]
    want = (h0 - prev[-1]) if prev else h0 - not_before
    span = float(np.clip(want, lead, lead * MAX_SPEED))
    span = min(span, h0 - not_before)                         # never replay what the last cut-in showed
    if span <= lead * 1.2:                                    # not enough before it: play straight through
        return straight()
    s0 = h0 - span
    n_lead = round(lead * FPS)
    frac = np.asarray(idx["frac"], np.float32)
    ta = np.arange(len(frac)) / ACT_FPS
    grid = np.linspace(s0, h0, 400)
    act = np.interp(grid, ta, frac) if len(frac) else np.zeros_like(grid)
    weight = 0.2 + np.clip(act / 0.002, 0, 1)                # busy stretches go slower than idle ones
    cum = np.concatenate([[0], np.cumsum((weight[1:] + weight[:-1]) / 2)])
    cum /= cum[-1]
    lead_t = np.interp(np.linspace(0, 1, n_lead, endpoint=False), cum, grid)
    hold_t = h0 + np.arange(nf - n_lead) / FPS
    return np.concatenate([lead_t, hold_t]), n_lead / FPS, span / lead


def _change_box(idx: dict, t: float) -> tuple[float, float, float, float] | None:
    """Where the screen changed around t, as fractions of the frame (union over ~2 s)."""
    boxes = idx["boxes"]
    i0, i1 = int(max(0, (t - 0.5) * ACT_FPS)), int(min(len(boxes), (t + 1.5) * ACT_FPS + 1))
    bs = [b for b in boxes[i0:i1] if b]
    if not bs:
        return None
    return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))


# ---------- drawing a cut-in ----------

def _box_geom(sw: int, sh: int) -> tuple[int, int, int, int]:
    ar = sw / sh if sh else 16 / 9
    bw, bh = 1640, 884                       # room above for the label, below for the shadow
    if ar > bw / bh:
        bh = int(bw / ar) // 2 * 2
    else:
        bw = int(bh * ar) // 2 * 2
    x, y = (W - bw) // 2 - 8, 136 + (884 - bh) // 2
    return x, y, bw, bh


def _decode(video: Path, t0: float, t1: float, fps: float, width: int, height: int):
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{max(0, t0):.3f}", "-t", f"{max(0.1, t1 - t0):.3f}", "-i", str(video),
           "-vf", f"fps={fps:.3f},scale={width}:{height}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = width * height * 3
    i = 0
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield max(0, t0) + i / fps, np.frombuffer(buf, np.uint8).reshape(height, width, 3)
            i += 1
    finally:
        p.stdout.close()
        p.wait()


def _frames_at(video: Path, ts: np.ndarray, fps: float, width: int, height: int):
    """One frame per wanted time (ts ascending), nearest decoded frame."""
    if len(ts) == 0:
        return
    gen = _decode(video, float(ts[0]) - 0.02, float(ts[-1]) + 0.1, fps, width, height)
    cur_t, cur = next(gen, (None, None))
    nxt_t, nxt = next(gen, (None, None))
    blank = np.zeros((height, width, 3), np.uint8)
    for t in ts:
        while nxt is not None and abs(nxt_t - t) <= abs(cur_t - t):
            cur_t, cur = nxt_t, nxt
            nxt_t, nxt = next(gen, (None, None))
        yield cur if cur is not None else blank
    gen.close()


def _hex_bgr(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)


def _overlay_ass(label: str, length: float, ff_until: float, speed: float, box: tuple) -> str:
    bx, by, bw, _ = box
    cream, black, red = ass_color(CREAM), ass_color(BLACK), ass_color(RED)
    L = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Tag,{DISPLAY_FONT},54,{cream},{cream},{red},{red},0,0,0,0,100,100,3,0,3,14,0,7,0,0,0,1
Style: FF,{BODY_FONT},40,{cream},{cream},{black},{black},1,0,0,0,100,100,3,0,3,12,0,9,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""]
    ts = captions._ts
    if label:
        slide = rf"\move(-500,{by - 96},{bx - 6},{by - 96},60,320)"
        L.append(f"Dialogue: 2,{ts(0.0)},{ts(length)},Tag,,0,0,0,,{{{slide}}}{captions._clean(label).upper()}")
    if ff_until > 0.6 and speed >= 1.5:
        n = int(round(speed))
        tri = "m 0 0 l 22 15 l 0 30 m 22 0 l 44 15 l 22 30"
        L.append(f"Dialogue: 2,{ts(0.05)},{ts(ff_until)},FF,,0,0,0,,{{\\an8\\pos({bx + bw // 2},{by - 92})\\fad(120,120)}}"
                 f"{{\\c{red}&\\p1}}{tri}{{\\p0\\c{cream}&}}  FAST-FORWARD {n}X")
    return "\n".join(L) + "\n"


def render_insert(idx: dict, at: float, length: float, label: str, out: Path, work: Path,
                  not_before: float = 0.0) -> dict:
    """One cut-in as its own 1920x1080 30 fps clip (no sound: his voice carries on underneath)."""
    import cv2

    ts, ff_until, speed = time_map(idx, at, length, HOLD_SHARE.get(label, 0.45), not_before)
    sw, sh = idx["width"], idx["height"]
    bx, by, bw, bh = _box_geom(sw, sh)
    n_lead = round(ff_until * FPS)
    # the lead-up: decoded small and only as often as needed
    span = (ts[n_lead - 1] - ts[0]) if n_lead > 1 else 0
    lead_fps = float(np.clip(3 * n_lead / max(span, 0.1), 6, 30)) if n_lead else 30
    # the moment: decoded big enough to push in on
    zoom_w = min(sw, int(bw * 1.6)) // 2 * 2
    zoom_h = int(round(zoom_w * sh / sw / 2)) * 2
    box = _change_box(idx, at)
    z_target, zc = 1.0, (0.5, 0.5)
    if box:
        bwf, bhf = box[2] - box[0], box[3] - box[1]
        if 0.002 < bwf * bhf < 0.8:
            # push in on the part that changed: to fit it when it's small, a nudge toward it when it's big
            z_target = float(np.clip(min(1 / (bwf * 1.35), 1 / (bhf * 1.35)), 1.15, 1.6))
            zc = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    if z_target < 1.08:
        z_target = 1.05  # a gentle push even when the whole screen changed

    bg = np.empty((H, W, 3), np.uint8)
    bg[:] = _hex_bgr(CREAM)
    black = _hex_bgr(BLACK)
    ass = work / f"{out.stem}.ass"
    ass.write_text(_overlay_ass(label, length, ff_until, speed, (bx, by, bw, bh)))
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-",
                            "-vf", f"ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'",
                            *_encode_args(crf=18), "-an", str(out)], stdin=subprocess.PIPE)

    def place(frame_small: np.ndarray, i: int) -> np.ndarray:
        f = bg.copy()
        e = min(1.0, i / 6.0)
        e = 1 - (1 - e) ** 3                                   # slide up into place
        dy = int(round((1 - e) * 48))
        y0 = by + dy
        cv2.rectangle(f, (bx + 16, y0 + 16), (bx + bw + 16, y0 + bh + 16), black, -1)   # hard poster shadow
        cv2.rectangle(f, (bx - 6, y0 - 6), (bx + bw + 6, y0 + bh + 6), black, -1)       # frame
        f[y0:y0 + bh, bx:bx + bw] = frame_small
        return f

    i = 0
    if n_lead:
        for fr in _frames_at(Path(idx["video"]), ts[:n_lead], lead_fps, bw, bh):
            enc.stdin.write(place(fr, i).tobytes())
            i += 1
    hold_ts = ts[n_lead:]
    nh = len(hold_ts)
    for k, fr in enumerate(_frames_at(Path(idx["video"]), hold_ts, 30.0, zoom_w, zoom_h)):
        p = min(1.0, max(0.0, (k - 0.25 * FPS) / (0.7 * FPS)))   # ease in over 0.7 s, a moment after it lands
        p = p * p * (3 - 2 * p)
        z = 1 + (z_target - 1) * p
        cw, ch = zoom_w / z, zoom_h / z
        cx = np.clip(0.5 * zoom_w + (zc[0] * zoom_w - 0.5 * zoom_w) * p, cw / 2, zoom_w - cw / 2)
        cy = np.clip(0.5 * zoom_h + (zc[1] * zoom_h - 0.5 * zoom_h) * p, ch / 2, zoom_h - ch / 2)
        x0, y0 = int(round(cx - cw / 2)), int(round(cy - ch / 2))
        crop = fr[y0:y0 + int(round(ch)), x0:x0 + int(round(cw))]
        small = cv2.resize(crop, (bw, bh), interpolation=cv2.INTER_AREA)
        enc.stdin.write(place(small, i).tobytes())
        i += 1
    total = round(length * FPS)
    last = place(small, i) if nh else bg
    while i < total:                                           # short source: hold the last frame
        enc.stdin.write(last.tobytes())
        i += 1
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError(f"rendering {out.name} failed")
    return {"fast_forward": round(ff_until, 2), "speed": round(speed, 1), "zoom": round(z_target, 2),
            "from": round(float(ts[0]), 2), "to": round(float(ts[-1]), 2)}


# ---------- the plan for an episode ----------

def render_all(inserts: list[dict], idxs: list[dict], out_dir: Path, work: Path, log=print) -> None:
    """Render every cut-in to out_dir/cut-in-NN.mp4 (sets ins["file"] and ins["render"])."""
    for old in out_dir.glob("cut-in-*.mp4"):
        old.unlink()
    shown: dict[int, float] = {}
    for k, ins in enumerate(inserts, 1):
        f = out_dir / f"cut-in-{k:02d}.mp4"
        ins["render"] = render_insert(idxs[ins["source"]], ins["at"], ins["e"] - ins["s"], ins["label"], f, work,
                                      shown.get(ins["source"], 0.0) if ins["at"] > shown.get(ins["source"], 0.0) else 0.0)
        ins["file"] = f
        shown[ins["source"]] = ins["render"]["to"]
        log(f"  cut-in {k}/{len(inserts)}: {ins['label']} {ins['render']}")


def plan_inserts(plan: dict, sources: list[dict], names: list[str], sents: list[dict], words: list[dict],
                 drop: set[int], to_edit, clips: Path, log=print) -> list[dict]:
    """Cut-ins in edit time: [{s, e, source, at, label, ...}]; also writes Clips/screen-inserts.json."""
    cfg = plan.get("screen") or {}
    by_id = {s["id"]: s for s in sents}
    manual = cfg.get("inserts")
    if manual:
        picks = []
        for m in manual:
            src = m.get("source", 0)
            if isinstance(src, str):
                src = next((i for i, n in enumerate(names) if src in (n, Path(n).name, Path(n).stem)), 0)
            picks.append({**m, "source": src, "at": parse_tc(m["at"]), "end_sentence": m.get("end_sentence", m["sentence"]),
                          "label": m.get("label") or label_for(by_id[m["sentence"]]["text"]), "picked_by": "plan"})
    elif cfg.get("auto", True):
        def edit_len(a: int, b: int) -> float:
            x, y = to_edit(by_id[a]["s"]), to_edit(by_id[b]["e"])
            return (y - x) if x is not None and y is not None else 0.0
        picks = match(sources, sents, words, drop, edit_len)
        if cfg.get("max_inserts"):
            picks = sorted(sorted(picks, key=lambda p: -p["score"])[:cfg["max_inserts"]], key=lambda p: p["sentence"])
    else:
        picks = []
    out = []
    for p in picks:
        a, b = by_id.get(p["sentence"]), by_id.get(p["end_sentence"])
        if not a or not b:
            continue
        s, e = to_edit(a["s"]), to_edit(b["e"])
        if s is None or e is None:
            continue
        # land a hair after he starts the line and hold a hair after it ends
        s, e = s + 0.25, e + 0.35
        if e - s < MIN_INSERT:
            e = s + MIN_INSERT
        if e - s > MAX_INSERT:
            e = s + MAX_INSERT
        gap = s - (out[-1]["e"] if out else -1e9)
        if out and gap < MIN_FACE:
            if gap <= 4.0 or p.get("picked_by") == "plan":
                # close behind the last one: run straight on, screen to screen, like a montage
                if gap > 0:
                    out[-1]["e"] = round(s * FPS) / FPS
                s = out[-1]["e"]
            elif p.get("score", 0) > out[-1].get("score", 0):
                out.pop()                      # too little of his face between: keep the stronger one
            else:
                continue
        if e - s < MIN_INSERT * 0.8:
            continue
        s, e = round(s * FPS) / FPS, round(e * FPS) / FPS
        out.append({**p, "s": s, "e": e})
    review = [{"sentence": p["sentence"], "end_sentence": p["end_sentence"], "source": names[p["source"]],
               "at": fmt_tc(p["at"]), "label": p["label"], "says": " ".join(by_id[i]["text"] for i in
               range(p["sentence"], p["end_sentence"] + 1) if i in by_id), **({"score": p["score"], "why": p["why"]}
               if "score" in p else {})} for p in out]
    (clips / "screen-inserts.json").write_text(json.dumps({"picked_by": "plan" if manual else "auto",
                                                           "inserts": review}, indent=1))
    log(f"screen cut-ins: {len(out)}" + "".join(f"\n  S{p['sentence']:04d} -> {names[p['source']]} @ {fmt_tc(p['at'])} "
                                              f"{p['label']}" for p in out))
    return out


def load_sources(paths: list[str], video: Path, clips: Path, plan: dict, model: str, log=print) -> tuple[list[dict], list[str]]:
    cfg = plan.get("screen") or {}
    named = list(paths) + list(cfg.get("sources", []))
    if not named:
        named = [str(d) for d in auto_source_dirs(video, clips)]
    srcs = find_sources(named, skip={video})
    if not srcs:
        return [], []
    work = clips / ".work" / "screen"
    work.mkdir(parents=True, exist_ok=True)
    idxs = [index_source(s, work, model, log) for s in srcs]
    return idxs, [str(s.video) for s in srcs]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.broll", description="Preview the screen-recording cut-ins")
    ap.add_argument("sources", nargs="*", help="screen recordings, Take One take folders, or folders of them")
    ap.add_argument("--clips", required=True, help="the episode's Clips folder (transcript.json)")
    ap.add_argument("--plan", help="episode.json (drop_sentences, screen)")
    ap.add_argument("--video", default="", help="the camera video (to find the episode's Screen folder)")
    ap.add_argument("--model", default=os.environ.get("CLIPENGINE_MODEL", "small.en"))
    ap.add_argument("--render", action="store_true", help="also render each cut-in to Clips/screen/")
    args = ap.parse_args(argv)
    clips = Path(args.clips)
    plan = json.loads(Path(args.plan).read_text()) if args.plan else {}
    tr = json.loads((clips / "transcript.json").read_text())
    idxs, names = load_sources(args.sources, Path(args.video or clips / "x"), clips, plan, args.model)
    if not idxs:
        print("No screen recordings found.")
        return 1
    ident = lambda t: t  # noqa: E731  (preview in source time)
    ins = plan_inserts(plan, idxs, names, tr["sentences"], tr["words"], set(plan.get("drop_sentences", [])), ident, clips)
    if args.render:
        d = clips / "screen"
        d.mkdir(exist_ok=True)
        render_all(ins, idxs, d, clips / ".work" / "screen")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
