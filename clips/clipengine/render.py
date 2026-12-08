"""Turn picked moments into finished vertical clips and the cold-open hook."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import captions
from .brand import FONTS_DIR, CREAM, ffmpeg_color, BADGE, badge_overlay
from .media import VideoInfo, run
from .reframe import shot_window, track

FPS = 30
OUT_W, OUT_H = 1080, 1920


@dataclass
class Sources:
    main: VideoInfo
    audio: Path                      # where the sound comes from (mic.wav, or the main video)
    audio_offset: float = 0.0        # audio time = main time + audio_offset
    angle2: VideoInfo | None = None
    angle2_offset: float = 0.0       # angle-2 time = main time + angle2_offset
    markers: list[dict] = field(default_factory=list)

    def angle(self, k: int) -> tuple[VideoInfo, float]:
        if k == 1 and self.angle2:
            return self.angle2, self.angle2_offset
        return self.main, 0.0


def slug(text: str, n: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:n].rstrip("-") or "clip"


def _ass_path(p: Path) -> str:
    # ffmpeg filter arguments need ':' '\' and "'" escaped
    return str(p).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


# ---------- shot planning ----------

def plan_shots(words: list[dict], start: float, end: float, two_cam: bool, seed: int = 0) -> list[dict]:
    """Cut points on natural pauses every ~4-8 s; alternate angles (or a punch-in on one camera)."""
    rng = random.Random(seed)
    dur = end - start
    gaps = []
    for a, b in zip(words, words[1:]):
        if start + 1 < a["e"] < end - 1.5:
            gap = b["s"] - a["e"]
            strong = bool(re.search(r"[.?!,]$", a["w"]))
            if gap >= 0.12 or strong:
                gaps.append(((a["e"] + b["s"]) / 2 - start, gap + (0.3 if strong else 0)))
    cuts, last = [0.0], 0.0
    while True:
        target = rng.uniform(4.5, 7.5)
        window = [(t, g) for t, g in gaps if last + 3.2 <= t <= last + 9.5]
        if not window or dur - last < 6.5:
            break
        t = max(window, key=lambda tg: tg[1] - abs(tg[0] - (last + target)) * 0.35)[0]
        cuts.append(t)
        last = t
    cuts.append(dur)
    shots = []
    for i in range(len(cuts) - 1):
        if two_cam:
            angle, zoom = i % 2, 1.0
            if i % 4 == 2:          # every so often, a tighter shot on the main angle
                zoom = 1.15
        else:
            angle, zoom = 0, (1.0 if i % 2 == 0 else 1.2)
        shots.append({"t0": cuts[i], "t1": cuts[i + 1], "angle": angle, "zoom": zoom})
    return shots


# ---------- rendering ----------

def _encode_args(crf: int = 16, preset: str = "veryfast") -> list[str]:
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(FPS)]


def render_vertical_shot(src: VideoInfo, src_start: float, n_frames: int, win: dict, out: Path) -> None:
    d = n_frames / FPS
    if win["x0"] == win["x1"]:
        x = f"{win['x0']:.0f}"
    else:  # smooth, eased pan across the shot
        c = f"min(1,t/{d:.3f})"
        x = f"{win['x0']:.1f}+({win['x1'] - win['x0']:.1f})*(3*pow({c},2)-2*pow({c},3))"
    vf = (f"fps={FPS},crop={win['w']}:{win['h']}:'{x}':{win['y']:.0f},"
          f"scale={OUT_W}:{OUT_H}:flags=lanczos,setsar=1")
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, src_start):.3f}", "-i", str(src.path),
         "-vf", vf, "-frames:v", str(n_frames), "-an", *_encode_args(), str(out)])


def concat(parts: list[Path], out: Path, copy: bool = True) -> None:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         *(["-c", "copy"] if copy else _encode_args()), str(out)])


def render_clip(n: int, clip: dict, src: Sources, words: list[dict], work: Path, out_dir: Path, log=print) -> dict:
    start, end = clip["start"], clip["end"]
    f0, f1 = round(start * FPS), round(end * FPS)
    length = (f1 - f0) / FPS
    two_cam = src.angle2 is not None
    shots = plan_shots(words, start, end, two_cam, seed=n)
    cdir = work / f"clip{n:02d}"
    cdir.mkdir(parents=True, exist_ok=True)

    tracks = {}
    for a in sorted({s["angle"] for s in shots}):
        vid, off = src.angle(a)
        tracks[a] = track(vid.path, start + off - 0.5, end + off + 0.5)
        found = sum(1 for _, d in tracks[a] if d)
        log(f"    angle {a + 1}: face found in {found}/{len(tracks[a])} sampled frames")

    parts = []
    for i, s in enumerate(shots):
        key = s["angle"]
        vid, off = src.angle(key)
        if key == 1 and not (0 <= start + s["t0"] + off and start + s["t1"] + off <= vid.duration):
            key, (vid, off) = 0, (src.main, 0.0)   # second phone wasn't rolling here
        win = shot_window(tracks[key], start + s["t0"] + off, start + s["t1"] + off,
                          vid.width, vid.height, s["zoom"])
        nf = round((start + s["t1"]) * FPS) - round((start + s["t0"]) * FPS) if i < len(shots) - 1 else \
            f1 - round((start + s["t0"]) * FPS)
        p = cdir / f"shot{i:02d}.mp4"
        render_vertical_shot(vid, round((start + s["t0"]) * FPS) / FPS + off, nf, win, p)
        parts.append(p)
    video = cdir / "video.mp4"
    concat(parts, video)

    title = clip.get("title") or ""
    ass = cdir / "captions.ass"
    # brand bug = the PBA badge, overlaid below once the title card is gone
    ass.write_text(captions.build_ass(words, start, length, title, show_brand=False))
    badge_from = min(3.6, length) if title else 0.0
    name = f"clip-{n:02d}-{slug(title)}"
    final = out_dir / f"{name}.mp4"
    a_start = start + src.audio_offset
    fc = (f"[0:v]ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[g];"
          + badge_overlay("g", "2:v", "v", 150, "(W-w)/2", "120", badge_from))
    af = f"loudnorm=I=-14:TP=-1.2:LRA=11,afade=t=in:d=0.04,afade=t=out:st={max(0, length - 0.35):.2f}:d=0.35"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-ss", f"{max(0, a_start):.3f}", "-t", f"{length:.3f}",
         "-i", str(src.audio), "-loop", "1", "-i", str(BADGE),
         "-filter_complex", fc, "-map", "[v]", "-map", "1:a", "-af", af,
         *_encode_args(crf=18, preset="medium"), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", "-shortest", str(final)])
    thumb = out_dir / f"{name}.jpg"
    run(["ffmpeg", "-y", "-v", "error", "-ss", "1.2", "-i", str(final), "-frames:v", "1", "-q:v", "3", str(thumb)])
    return {**clip, "file": final.name, "thumbnail": thumb.name, "length": round(length, 2),
            "shots": len(shots), "angles_used": sorted({s["angle"] + 1 for s in shots})}


# ---------- cold-open hook (16:9, for the top of the episode) ----------

HOOK_W, HOOK_H = 1920, 1080


def _music(length: float, hit_at: float, sr: int = 48000) -> np.ndarray:
    """A simple tension bed: heartbeat sub-pulse speeding up, a rising swell, then a hit."""
    t = np.arange(int(length * sr)) / sr
    out = np.zeros_like(t)
    # heartbeat: pulses get closer together as it builds
    beat_t, period = 0.0, 0.9
    while beat_t < hit_at - 0.2:
        for dt, amp in ((0.0, 1.0), (0.18, 0.6)):
            bt = beat_t + dt
            seg = (t >= bt) & (t < bt + 0.35)
            tt = t[seg] - bt
            out[seg] += amp * 0.55 * np.sin(2 * np.pi * 48 * tt) * np.exp(-tt * 14)
        beat_t += period
        period = max(0.42, period * 0.94)
    # swell: detuned low drone getting louder
    ramp = np.clip(t / max(0.1, hit_at), 0, 1) ** 2 * (t < hit_at)
    drone = (np.sin(2 * np.pi * 73.4 * t) + 0.6 * np.sin(2 * np.pi * 110.3 * t) + 0.3 * np.sin(2 * np.pi * 146.2 * t))
    out += 0.12 * drone * ramp
    rng = np.random.default_rng(1)
    noise = rng.standard_normal(len(t))
    k = np.ones(40) / 40
    noise = np.convolve(noise, k, mode="same")
    out += 0.25 * noise * ramp ** 2
    # the hit
    seg = t >= hit_at
    tt = t[seg] - hit_at
    out[seg] += 0.9 * np.sin(2 * np.pi * 42 * tt) * np.exp(-tt * 2.2) + 0.25 * rng.standard_normal(seg.sum()) * np.exp(-tt * 9)
    out /= max(1e-6, np.abs(out).max())
    return (out * 0.5).astype(np.float32)


def _write_wav(path: Path, x: np.ndarray, sr: int = 48000) -> None:
    import wave
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _fit_16x9(src: VideoInfo, zoom: float) -> str:
    if src.aspect >= 16 / 9 - 0.01:
        cw = src.height * 16 / 9 / zoom
        ch = src.height / zoom
    else:
        cw = src.width / zoom
        ch = cw * 9 / 16
    cw, ch = int(cw) // 2 * 2, int(min(ch, src.height)) // 2 * 2
    return f"crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})/2,scale={HOOK_W}:{HOOK_H}:flags=lanczos,setsar=1"


def render_hook(bites: list[dict], src: Sources, words: list[dict], work: Path, out_dir: Path, log=print) -> dict | None:
    if not bites:
        return None
    hdir = work / "hook"
    hdir.mkdir(parents=True, exist_ok=True)
    gap = 0.2
    parts, timeline, pos = [], [], 0.0
    for i, b in enumerate(bites):
        f = max(1, round((b["end"] - b["start"]) * FPS))
        d = f / FPS
        angle = (i % 2) if src.angle2 else 0
        vid, off = src.angle(angle)
        zoom = 1.0 if i % 2 == 0 else 1.12
        p = hdir / f"bite{i:02d}.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{b['start'] + off:.3f}", "-i", str(vid.path),
             "-ss", f"{b['start'] + src.audio_offset:.3f}", "-i", str(src.audio),
             "-map", "0:v", "-map", "1:a", "-vf", f"fps={FPS},{_fit_16x9(vid, zoom)}", "-frames:v", str(f),
             "-t", f"{d:.3f}", *_encode_args(), "-c:a", "aac", "-ar", "48000", "-ac", "2", str(p)])
        parts.append(p)
        timeline.append((pos, b))
        pos += d
        g = hdir / f"gap{i:02d}.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={HOOK_W}x{HOOK_H}:r={FPS}",
             "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{gap:.3f}", *_encode_args(),
             "-c:a", "aac", "-ar", "48000", "-ac", "2", str(g)])
        parts.append(g)
        pos += gap
    hit_at = pos
    card_len = 2.6
    card = hdir / "card.mp4"
    card_ass = hdir / "card.ass"
    card_ass.write_text(captions.title_card_ass(HOOK_W, HOOK_H, card_len))
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={ffmpeg_color(CREAM)}:s={HOOK_W}x{HOOK_H}:r={FPS}",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{card_len:.3f}",
         "-vf", f"ass='{_ass_path(card_ass)}':fontsdir='{_ass_path(FONTS_DIR)}'", *_encode_args(),
         "-c:a", "aac", "-ar", "48000", "-ac", "2", str(card)])
    parts.append(card)
    total = pos + card_len
    joined = hdir / "joined.mp4"
    concat(parts, joined, copy=False)

    ass = hdir / "captions.ass"
    ass.write_text(captions.hook_ass(words, timeline, HOOK_W, HOOK_H))
    music = hdir / "music.wav"
    _write_wav(music, _music(total, hit_at))
    final = out_dir / "hook-cold-open.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(joined), "-i", str(music),
         "-filter_complex",
         f"[0:v]ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[v];"
         f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[voice];[1:a]volume=0.32,aformat=channel_layouts=stereo[m];"
         f"[voice][m]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95,aresample=48000[a]",
         "-map", "[v]", "-map", "[a]", *_encode_args(crf=18, preset="medium"), "-c:a", "aac", "-b:a", "192k",
         "-ar", "48000", "-movflags", "+faststart", str(final)])
    log(f"  hook: {len(bites)} soundbites, {total:.1f}s")
    return {"file": final.name, "length": round(total, 2),
            "soundbites": [{"start": b["start"], "end": b["end"], "text": b.get("text", "")} for b in bites]}
