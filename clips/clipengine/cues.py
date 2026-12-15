"""Cue markers from the approval screen's filming viewer.

While the host films, the viewer logs every beat he moves to, plus G (good bit) and X (cut this),
as seconds after the clap. It saves them to <Episode>/Raw/cue-markers.json on the Mac:

    {"episode": "ep1", "title": "...", "takes": [
        {"part": "a", "clapAt": 1796720564704,          # wall clock, ms
         "cues":  [{"t": 0.9, "id": "cold", "title": "Cold open", "chapter": "", "kind": "beat"}, ...],
         "marks": [{"t": 61.6, "kind": "good", "beat": "why"}, ...]}]}

Here we find the clap in the camera's sound, so viewer time 0 = the clap in the video, and turn the
cues into chapters (sentence ids, the shape episode.json uses) and the marks into source times.

    python -m clipengine.cues cue-markers.json --video cam-a.mov --clips Clips [--take -1] [--plan episode.json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .media import extract_audio, read_wav
from .sync import HOP, _onsets


def find_for(video: Path) -> Path | None:
    """cue-markers.json next to the video, in its Raw folder, or one level up."""
    v = Path(video).resolve()
    for d in (v.parent, v.parent / "Raw", v.parent.parent / "Raw", v.parent.parent):
        p = d / "cue-markers.json"
        if p.exists():
            return p
    return None


def load(path: Path) -> dict:
    d = json.loads(Path(path).read_text())
    d["takes"] = [t for t in d.get("takes", []) if t.get("clapAt")]
    return d


def pick_take(doc: dict, take: int | None = None, part: str | None = None, video: Path | None = None) -> dict | None:
    """The logged take for this recording: by index or part when asked, else the one whose clap came
    soonest after the video started rolling (Episode 1 has part a and part b in one log), else the last."""
    takes = doc.get("takes", [])
    if part:
        takes = [t for t in takes if t.get("part") == part] or takes
    if not takes:
        return None
    if take is not None:
        return takes[take]
    if video is not None and len(takes) > 1:
        from .phones import _meta
        when, dur = _meta(Path(video))
        if when is not None:
            start = when.timestamp() * 1000
            inside = [t for t in takes if start - 60_000 <= t["clapAt"] <= start + max(dur, 60) * 1000]
            if inside:
                return min(inside, key=lambda t: t["clapAt"] - start)
    return takes[-1]


def find_clap(media: Path, work: Path, search: float = 150.0) -> tuple[float, float]:
    """Seconds into `media` of the clap: the sharpest transient in the first `search` seconds.

    Returns (time, strength). Strength is the onset (in standard deviations) weighted by how clap-like
    it is; a real clap scores well above 10, a hard consonant in the middle of talking well below.
    """
    work.mkdir(parents=True, exist_ok=True)
    wav = extract_audio(media, work / "clap.wav", sr=8000, dur=search)
    x, sr = read_wav(wav)
    on = _onsets(x, sr)
    score = on * _clap_shape(x, sr, len(on))
    i = int(np.argmax(score))
    return float(i * HOP), float(score[i])


def _clap_shape(x: np.ndarray, sr: int, n: int) -> np.ndarray:
    """Weight for each onset by how clap-like it is: loud against the half second before it (a clap
    comes out of the "ready... 3, 2, 1" hush, a hard consonant comes in the middle of talking) and
    short (it dies away within a quarter second). Plain loudness alone picks plosives."""
    hop = int(sr * HOP)
    e = (x[: n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-9
    db = 10 * np.log10(e)
    k = int(0.5 / HOP)
    c = np.cumsum(np.concatenate([[0.0], e]))
    before = np.full(n, np.inf)
    idx = np.arange(n)
    ok = idx >= k
    before[ok] = 10 * np.log10((c[idx[ok] - 2] - c[idx[ok] - k]) / (k - 2) + 1e-9)
    j = np.minimum(idx + int(0.25 / HOP), n - 1)
    peak = np.maximum.reduce([db[np.minimum(idx + d, n - 1)] for d in range(3)])
    jump = np.clip(peak - before, 0, 40)                   # dB above the hush before it
    decay = np.clip(peak - db[j], 0, 30)                   # dB it has fallen a quarter second later
    w = 0.3 + jump / 20 + decay / 30
    w[:k] = 0.3 + decay[:k] / 30                           # no "before" at the very start
    return w


def chapters(take: dict, clap_t: float, sentences: list[dict], min_gap: float = 20.0) -> list[list]:
    """[[sentence id, chapter name], ...] for every logged beat that names a chapter.

    Each chapter starts at the first sentence that begins at or after (clap + cue time - 2 s), so a
    line he starts just before pressing the clicker still lands in the right chapter. Beats shorter
    than `min_gap` seconds fold into the next one, and repeats of the same name are dropped.
    """
    cues = [c for c in take.get("cues", []) if c.get("chapter")]
    out: list[list] = []
    for j, c in enumerate(cues):
        t = clap_t + float(c["t"]) - 2.0
        nxt = cues[j + 1]["t"] if j + 1 < len(cues) else None
        if nxt is not None and float(nxt) - float(c["t"]) < min_gap:
            continue
        s = next((s for s in sentences if s["s"] >= t), None)
        if s is None:
            break
        if out and (out[-1][1] == c["chapter"] or out[-1][0] == s["id"]):
            continue
        out.append([s["id"], c["chapter"]])
    return out


def take_chapters(video: Path, sentences: list[dict], min_gap: float = 20.0) -> list[list]:
    """Chapters from Take One's own cue markers (the "Next cue" button while recording for an episode).

    Take One saves them in take.json next to the camera file, as markers with a `title`, timed from the
    start of the take (the same clock as the camera file), so no clap is needed.
    """
    tj = Path(video).resolve().parent / "take.json"
    if not tj.exists():
        return []
    try:
        ms = json.loads(tj.read_text()).get("markers", [])
    except (ValueError, OSError):
        return []
    fake = {"cues": [{"t": float(m["time"]), "chapter": m["title"].strip()}
                     for m in sorted(ms, key=lambda m: m.get("time", 0)) if (m.get("title") or "").strip()]}
    return chapters(fake, 0.0, sentences, min_gap)


def marks(take: dict, clap_t: float) -> list[dict]:
    """Good bits and cuts as source times in the video."""
    return [{"kind": m.get("kind"), "beat": m.get("beat", ""), "t": round(clap_t + float(m["t"]), 2)}
            for m in take.get("marks", [])]


def apply(plan: dict, video: Path, clips: Path, sentences: list[dict], work: Path,
          cue_file: Path | None = None) -> dict | None:
    """Fill plan["chapters"] from the viewer's cues when the plan has none. Returns a summary or None."""
    p = cue_file or find_for(video)
    if not p:
        if not plan.get("chapters"):        # no viewer log: use Take One's own cue markers, if any
            ch = take_chapters(Path(video), sentences)
            if ch:
                plan["chapters"] = ch
                info = {"cue_file": str(Path(video).resolve().parent / "take.json"), "clap": 0.0,
                        "marks": [], "chapters": ch}
                (Path(clips) / "cue-marks.json").write_text(json.dumps(info, indent=1))
                return info
        return None
    take = pick_take(load(p), part=plan.get("part"), video=Path(video))
    if not take:
        return None
    clap_t, strength = find_clap(Path(video), work)
    info = {"cue_file": str(p), "clap": round(clap_t, 2), "clap_strength": round(strength, 1),
            "marks": marks(take, clap_t)}
    if not plan.get("chapters"):
        ch = chapters(take, clap_t, sentences)
        if ch:
            plan["chapters"] = ch
            info["chapters"] = ch
    (Path(clips) / "cue-marks.json").write_text(json.dumps(info, indent=1))
    return info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.cues")
    ap.add_argument("cues", help="cue-markers.json from the filming viewer")
    ap.add_argument("--video", required=True, help="camera A video (the one with the clap)")
    ap.add_argument("--clips", required=True, help="clip engine output folder with transcript.json")
    ap.add_argument("--take", type=int, default=None, help="which take (default: the last)")
    ap.add_argument("--part", help="Episode 1: a or b")
    ap.add_argument("--plan", help="episode.json to write chapters into (only if it has none)")
    a = ap.parse_args(argv)
    clips = Path(a.clips)
    tr = json.loads((clips / "transcript.json").read_text())
    take = pick_take(load(Path(a.cues)), a.take, a.part)
    if not take:
        print("no takes with a clap in", a.cues)
        return 1
    clap_t, strength = find_clap(Path(a.video), clips / ".work" / "cues")
    ch = chapters(take, clap_t, tr["sentences"])
    mk = marks(take, clap_t)
    print(f"clap at {clap_t:.2f}s (strength {strength:.1f}); {len(ch)} chapters, {len(mk)} marks")
    by = {s["id"]: s for s in tr["sentences"]}
    for sid, name in ch:
        print(f"  {by[sid]['s']:8.1f}s  {name}: {by[sid]['text'][:60]}")
    for m in mk:
        print(f"  {m['t']:8.1f}s  {m['kind']} ({m['beat']})")
    (clips / "cue-marks.json").write_text(json.dumps({"cue_file": a.cues, "clap": clap_t, "chapters": ch, "marks": mk}, indent=1))
    if a.plan:
        pp = Path(a.plan)
        plan = json.loads(pp.read_text())
        if not plan.get("chapters"):
            plan["chapters"] = ch
            pp.write_text(json.dumps(plan, indent=1))
            print("chapters written to", pp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
