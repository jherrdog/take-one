"""Turn picked moments into finished vertical clips and the cold-open hook."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import captions, taste
from .brand import FONTS_DIR, CREAM, ffmpeg_color, BADGE, badge_overlay
from .media import VideoInfo, concat_line, probe, run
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
    # For use inside '...' in a filter graph: ':' and '\' escaped; a "'" (an episode called "You Can't
    # Make Jesus Up") closes the quote, adds the quote escaped for both of ffmpeg's parsing levels, reopens.
    return str(p).replace("\\", "/").replace(":", r"\:").replace("'", "'" + "\\" * 3 + "''")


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


def finished_encode_args() -> list[str]:
    """For picture that's done: no later step encodes it again. "stitchable" gives every part the same H.264 header,
    so `join_finished` can put them end to end as they are."""
    return [*_encode_args(crf=18, preset="medium"), "-x264-params", "stitchable=1"]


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
    lst.write_text("".join(concat_line(p.resolve()) for p in parts))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         *(["-c", "copy"] if copy else _encode_args()), str(out)])


def join_finished(parts: list[Path], out: Path, work: Path) -> list[float]:
    """Put finished parts (picture only) end to end without encoding them again: no wait and no quality lost. A part
    that was encoded differently (a cold open from an older version, say) is encoded once more, alone, and it says so.
    Returns each part's length on screen."""
    def ready(p: Path, pic: Path, how: list[str]) -> str:
        """The part's picture in its own file, and what it has to share with the others to be joined as it is."""
        run(["ffmpeg", "-y", "-v", "error", "-i", str(p), "-map", "0:v:0", *how, "-bsf:v",
             "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1", str(pic)])
        return run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_data_hash", "md5", "-show_entries",
                    "stream=extradata_hash,time_base,width,height,r_frame_rate", "-of", "csv=p=0", str(pic)]).stdout

    pics = [work / f"join{i:02d}.mp4" for i in range(len(parts))]
    kinds = [ready(p, pic, ["-c", "copy"]) for p, pic in zip(parts, pics)]
    lengths = [probe(p).duration for p in pics]
    main = kinds[lengths.index(max(lengths))]
    for i, p in enumerate(parts):
        if kinds[i] != main:
            print(f"  {p.name} was encoded differently: encoding it once more so the parts join", flush=True)
            kinds[i] = ready(p, pics[i], finished_encode_args())
            lengths[i] = probe(pics[i]).duration
    if len(set(kinds)) > 1:
        print("  the parts still differ: encoding the whole picture once more (slower)", flush=True)
    concat(pics, out, copy=len(set(kinds)) == 1)
    for p in pics:
        p.unlink()
    return lengths


TIGHT_GAP = 0.30      # in a tight clip, a pause longer than this becomes a jump cut
TIGHT_LEAD, TIGHT_TAIL = 0.06, 0.14


def tight_segments(words: list[dict], start: float, end: float, drop: set[int] | None = None,
                   sentences: list[dict] | None = None, max_gap: float = TIGHT_GAP) -> list[tuple[float, float]]:
    """Source ranges to keep for a high-energy clip: pauses over max_gap and dropped
    sentences (false starts, "Now,", "This,") are cut out. Returns [(s, e), ...]."""
    dropped = []
    for x in sentences or []:
        if drop and x["id"] in drop:
            dropped.append((x["s"] - 0.01, x["e"] + 0.01))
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
    for r in runs:
        s0 = max(start, r[0]["s"] - TIGHT_LEAD)
        e0 = min(end, r[-1]["e"] + TIGHT_TAIL)
        if segs and s0 < segs[-1][1]:
            s0 = segs[-1][1]
        if e0 - s0 > 0.1:
            segs.append((s0, e0))
    return segs


def render_clip(n: int, clip: dict, src: Sources, words: list[dict], work: Path, out_dir: Path, log=print,
                sentences: list[dict] | None = None) -> dict:
    """One vertical clip. clip["tight"] (default on) cuts pauses into punch-in jump cuts for energy;
    clip["drop_sentences"] leaves out false starts. clip["launch"] adds the show-launch end tag."""
    style = clip.get("style") or "human"
    from .quality import refused
    no = refused(clip, words, sentences, f"clip-{n:02d}-{slug(clip.get('title') or '')}", log)
    if no:
        return no
    if style == "human":
        # the house style (the host, 2026-12-10): steady frame, calm captions, cleaned voice. With the studio's
        # second phone it changes angle on a new thought (camera B file time = main time + angle2_offset).
        # Every short then goes through the quality gate (clipengine.quality): checked against his bar,
        # fixed and re-rendered when it can be, held back when it can't. "quality": false skips it.
        from .shorts import render_short
        clip = taste.apply(clip, taste.load())
        if clip.get("taste"):
            log("    the show's taste: " + " ".join(clip["taste"]))
        name = f"clip-{n:02d}-{slug(clip.get('title') or '')}"
        angle_b = [(src.angle2, -src.angle2_offset)] if src.angle2 is not None else None

        def go(plan):
            return render_short(n, plan, [(src.main, 0.0)], src.audio, src.audio_offset, words, work, out_dir,
                                name, log, sentences, angle_b=angle_b,
                                voice=plan.get("voice") or ("mv7" if src.audio != src.main.path else "phone"))
        if clip.get("quality") is False:
            res = go(clip)
            res.pop("_qa", None)
            return res
        from .quality import checked_render
        return checked_render(go, clip, words, sentences, out_dir, log)
    start, end = clip["start"], clip["end"]
    two_cam = src.angle2 is not None
    tight = clip.get("tight", True)
    segs = tight_segments(words, start, end, clip.get("drop_sentences"), sentences) if tight \
        else [(start, end)]
    cdir = work / f"clip{n:02d}"
    cdir.mkdir(parents=True, exist_ok=True)

    # every segment is split into shots on natural pauses; framing alternates at every cut
    plan, k = [], 0          # (src_t0, n_frames, angle, zoom)
    for si, (s0, e0) in enumerate(segs):
        sh = plan_shots(words, s0, e0, two_cam, seed=n * 100 + si)
        for j, x in enumerate(sh):
            a0 = s0 + x["t0"]
            f_a = round(a0 * FPS)
            f_b = round(e0 * FPS) if j == len(sh) - 1 else round((s0 + x["t1"]) * FPS)
            if f_b - f_a < 2:
                continue
            if two_cam:
                angle, zoom = k % 2, (1.15 if k % 4 == 2 else 1.0)
            else:
                angle, zoom = 0, (1.0 if k % 2 == 0 else 1.2)
            plan.append((f_a / FPS, f_b - f_a, angle, zoom))
            k += 1
    length = sum(p[1] for p in plan) / FPS

    tracks = {}
    for a in sorted({p[2] for p in plan}):
        vid, off = src.angle(a)
        tracks[a] = track(vid.path, start + off - 0.5, end + off + 0.5)
        found = sum(1 for _, d in tracks[a] if d)
        log(f"    angle {a + 1}: face found in {found}/{len(tracks[a])} sampled frames")

    parts, remap, pos = [], [], 0.0
    for i, (t0, nf, key, zoom) in enumerate(plan):
        vid, off = src.angle(key)
        if key == 1 and not (0 <= t0 + off and t0 + nf / FPS + off <= vid.duration):
            key, (vid, off) = 0, (src.main, 0.0)   # second phone wasn't rolling here
        win = shot_window(tracks[key], t0 + off, t0 + nf / FPS + off, vid.width, vid.height, zoom)
        p = cdir / f"shot{i:02d}.mp4"
        render_vertical_shot(vid, t0 + off, nf, win, p)
        parts.append(p)
        remap.append((t0, t0 + nf / FPS, pos))
        pos += nf / FPS
    video = cdir / "video.mp4"
    concat(parts, video)

    # words on the clip's own clock (jump cuts removed)
    cw = []
    for w in words:
        m = (w["s"] + w["e"]) / 2
        for a, b, p0 in remap:
            if a <= m < b:
                cw.append({**w, "s": max(0.0, w["s"] - a + p0), "e": min(p0 + b - a, w["e"] - a + p0)})
                break

    title = clip.get("title") or ""
    ass = cdir / "captions.ass"
    # brand bug = the show badge, overlaid below once the title card is gone
    ass.write_text(captions.build_ass(cw, 0.0, length, title, show_brand=False,
                                      pitch_reminder=clip.get("pitch_reminder"), launch=bool(clip.get("launch"))))
    badge_from = min(3.6, length) if title else 0.0
    name = f"clip-{n:02d}-{slug(title)}"
    final = out_dir / f"{name}.mp4"

    # the sound: the same ranges, each with a tiny fade so cuts don't click
    chain, labels = [], []
    for i, (a, b, _) in enumerate(remap):
        d = b - a
        chain.append(f"[1:a]atrim={a + src.audio_offset:.4f}:{b + src.audio_offset:.4f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.008,afade=t=out:st={max(0, d - 0.012):.4f}:d=0.012[a{i}]")
        labels.append(f"[a{i}]")
    chain.append("".join(labels) + f"concat=n={len(labels)}:v=0:a=1,"
                 f"loudnorm=I=-14:TP=-1.2:LRA=11,afade=t=in:d=0.04,"
                 f"afade=t=out:st={max(0, length - 0.35):.2f}:d=0.35[aout]")
    fc = (f"[0:v]ass='{_ass_path(ass)}':fontsdir='{_ass_path(FONTS_DIR)}'[g];"
          + badge_overlay("g", "2:v", "v", 130, "W-w-70", "150", badge_from) + ";" + ";".join(chain))  # badge top right: centred, it sat on his cap
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(src.audio), "-loop", "1", "-i", str(BADGE),
         "-filter_complex", fc, "-map", "[v]", "-map", "[aout]",
         *_encode_args(crf=18, preset="medium"), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-map_metadata", "-1", "-movflags", "+faststart", "-t", f"{length:.3f}", str(final)])
    thumb = out_dir / f"{name}.jpg"
    run(["ffmpeg", "-y", "-v", "error", "-ss", "1.2", "-i", str(final), "-frames:v", "1", "-q:v", "3", str(thumb)])
    cut = (end - start) - length
    if cut > 0.05:
        log(f"    tightened: {end - start:.1f}s -> {length:.1f}s ({len(segs)} pieces)")
    return {**clip, "file": final.name, "thumbnail": thumb.name, "length": round(length, 2),
            "source_length": round(end - start, 2), "jump_cuts": max(0, len(segs) - 1),
            "shots": len(plan), "angles_used": sorted({p[2] + 1 for p in plan})}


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
             "-map", "0:v", "-map", "1:a", "-vf", f"{vid.look + ',' if vid.look else ''}fps={FPS},{_fit_16x9(vid, zoom)}", "-frames:v", str(f),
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
