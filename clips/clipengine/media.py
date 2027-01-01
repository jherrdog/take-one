"""Small wrappers around ffmpeg/ffprobe."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import gentle

# Homebrew's plain "ffmpeg" lost libass and freetype in 2025 (no captions, no text), so the engine
# prefers the keg-only "ffmpeg-full" when it's there. setup (make-clips.sh in Take One) installs it when it's missing.
for _full in ("/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin"):
    if os.path.exists(os.path.join(_full, "ffmpeg")):
        if not os.environ.get("PATH", "").startswith(_full):
            os.environ["PATH"] = _full + os.pathsep + os.environ.get("PATH", "")
        break

gentle.start()          # CLIPENGINE_GENTLE=1: low priority, few threads, from the first step on


def concat_line(p) -> str:
    """One line of an ffmpeg concat list. A ' in the path (an episode called "You Can't Make Jesus Up")
    must be written '\\'' or ffmpeg cuts the path short there."""
    return "file '" + str(p).replace("'", "'\\''") + "'\n"


def need(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise SystemExit(f"{tool} is not installed. On a Mac: brew install ffmpeg-full")
    return path


def has_captions() -> bool:
    """True when this ffmpeg can burn in captions (libass)."""
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(line.split()[1:2] == ["ass"] for line in out.splitlines() if len(line.split()) > 1)


def run(cmd: list[str], quiet: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, capture_output=quiet, text=True)
    if res.returncode != 0:
        tail = (res.stderr or "")[-2000:] if quiet else ""
        if "No such filter: 'ass'" in tail or ("ass=" in " ".join(map(str, cmd)) and not has_captions()):
            tail += ("\nThis Mac's ffmpeg can't draw captions (Homebrew's plain ffmpeg has no libass). "
                     "Fix: brew install ffmpeg-full (make-clips.sh does it for you).")
        raise RuntimeError(f"command failed: {' '.join(map(str, cmd[:6]))} ...\n{tail}")
    return res


@dataclass
class VideoInfo:
    path: Path
    width: int          # as displayed (rotation applied)
    height: int
    fps: float
    duration: float
    has_audio: bool
    has_video: bool
    look: str = ""      # a filter that matches this camera's colour to camera A ("" = as filmed)

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.height else 1.0


def probe(path: Path) -> VideoInfo:
    need("ffprobe")
    out = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]).stdout
    data = json.loads(out)
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
              and s.get("disposition", {}).get("attached_pic", 0) == 0), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    dur = float(data.get("format", {}).get("duration") or 0)
    if v is None:
        return VideoInfo(path, 0, 0, 0, dur, a is not None, False)
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    rot = int(v.get("tags", {}).get("rotate", rot))
    if abs(rot) % 180 == 90:
        w, h = h, w
    num, _, den = (v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 30.0
    if not 1 < fps < 241:
        fps = 30.0
    return VideoInfo(path, w, h, fps, dur or float(v.get("duration") or 0), a is not None, True)


def extract_audio(src: Path, out: Path, sr: int = 16000, start: float = 0.0, dur: float | None = None) -> Path:
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src)]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(out)]
    run(cmd)
    return out


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
        ch = w.getnchannels()
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


LOOK_VERSION = 1       # raise it when faces are found, or HDR is turned into SDR, in a new way: old answers are then redone


def text_key(*parts) -> str:
    """A short name for exactly these inputs (words, settings, other keys)."""
    import hashlib
    return hashlib.sha1(json.dumps([LOOK_VERSION, *parts], sort_keys=True, default=str).encode()).hexdigest()[:12]


def together(jobs: list, at_once: int = 0) -> None:
    """Run small independent jobs (functions with no arguments) a few at a time. The first failure is raised, as it
    would be one by one."""
    from concurrent.futures import ThreadPoolExecutor
    at_once = at_once or int(os.environ.get("CLIPENGINE_AT_ONCE") or 0) or max(1, min(4, (os.cpu_count() or 2) // 3))
    if at_once == 1 or len(jobs) < 2:
        for j in jobs:
            j()
        return
    with ThreadPoolExecutor(at_once) as ex:
        runs = [ex.submit(j) for j in jobs]
        try:
            for r in runs:
                r.result()
        except BaseException:
            for r in runs:
                r.cancel()
            raise


SPARE_DAYS = 2          # how long a shot no edit uses any more is kept


def tidy_shots(folder: Path, used: list[Path]) -> None:
    """Shots an edit no longer uses stay a couple of days, so undoing a change or trying it again doesn't make them
    twice; then they go. What a stopped run left half made goes now."""
    import time
    for p in used:
        os.utime(p)
    for p in set(folder.glob("shot*.*")) - set(used):
        if p.suffix != ".mp4" or ".part" in p.name or time.time() - p.stat().st_mtime > SPARE_DAYS * 86400:
            p.unlink()


def shot_name(cmd: list, *files: Path) -> str:
    """A name made from everything that decides what a shot looks like: how it's made, and from which recording. Two
    different shots never share one, so a saved shot can be used again only when it is the same shot."""
    import hashlib
    return hashlib.sha1("\n".join([*map(str, cmd), *(file_key(f) for f in files)]).encode()).hexdigest()[:16]


def key_gap(path: Path, look: float = 20.0) -> float:
    """The longest time between a recording's own whole pictures (keyframes), from its first `look` seconds."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries",
                          "frame=pts_time", "-of", "csv=p=0", "-read_intervals", f"%+{look:g}", str(path)],
                         capture_output=True, text=True).stdout
    ts = []
    for ln in out.split():
        try:
            ts.append(float(ln.strip(",")))
        except ValueError:
            pass
    return max((b - a for a, b in zip(ts, ts[1:])), default=float("inf"))


def fast_look(path: Path, fps: float) -> list[str]:
    """ffmpeg options that make a sparse look through a recording several times faster: only its whole pictures are
    read, with the Mac's video hardware. [] when those are too far apart for `fps`, or it can't be done here."""
    if key_gap(path) > 0.55 / fps:
        return []
    opts = ["-skip_frame", "nokey"]
    if sys.platform == "darwin":
        opts = ["-hwaccel", "videotoolbox", *opts]
    ok = subprocess.run(["ffmpeg", "-v", "error", *opts, "-t", "2", "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-"],
                        capture_output=True)
    return opts if ok.returncode == 0 and ok.stdout else []


def decode_args(v: VideoInfo) -> list[str]:
    """Read 4K on a Mac's video chip: same picture, sooner. Smaller video is no faster that way."""
    return ["-hwaccel", "videotoolbox"] if sys.platform == "darwin" and max(v.width, v.height) >= 2560 else []


def file_key(path: Path) -> str:
    """Names one exact file: a new recording under an old name is never taken for the old one."""
    st = Path(path).stat()
    return f"{Path(path).name}-{st.st_size}-{int(st.st_mtime)}"


def gray_frames(path: Path, start: float, dur: float, fps: float, width: int = 480, fast: bool = False):
    """Yield (t, gray frame) sampled at `fps` between start and start+dur. fast: for a sparse look (see fast_look)."""
    need("ffmpeg")
    info = probe(path)
    h = int(round(width / info.aspect / 2) * 2) or width
    cmd = ["ffmpeg", "-v", "error", *(fast_look(path, fps) if fast else []),
           "-ss", f"{max(0, start):.3f}", "-t", f"{dur:.3f}", "-i", str(path),
           "-vf", f"fps={fps},scale={width}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = width * h
    i = 0
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield start + i / fps, np.frombuffer(buf, dtype=np.uint8).reshape(h, width)
            i += 1
    finally:
        p.stdout.close()
        p.wait()


def fmt_tc(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:04.1f}" if h else f"{int(m):02d}:{s:04.1f}"


def parse_tc(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    parts = [float(p) for p in str(v).strip().split(":")]
    t = 0.0
    for p in parts:
        t = t * 60 + p
    return t


def movavg(x, k: int):
    """Centred moving average (same length as x), O(n) with a running sum."""
    x = np.asarray(x, dtype=np.float64)
    k = max(1, int(k))
    c = np.cumsum(np.concatenate([np.zeros(1), x]))
    half = k // 2
    idx = np.arange(len(x))
    lo = np.clip(idx - half, 0, len(x))
    hi = np.clip(idx - half + k, 0, len(x))
    return ((c[hi] - c[lo]) / k).astype(np.float32)


# ---------------------------------------------------------------- which camera made a file

def camera_make(path: Path) -> str:
    """"sony" (XAVC files from an Alpha/FX camera), "apple" (iPhone) or "" when the file doesn't say.

    A Sony clip says so in its sidecar (C0001M01.XML next to C0001.MP4, on the card) or in its file brand
    (XAVC); an iPhone video carries Apple's make tag. Used to tell camera A from camera B without names."""
    side = path.with_name(path.stem + "M01.XML")
    try:
        if side.exists() and "sony" in side.read_text(errors="ignore")[:4000].lower():
            return "sony"
        out = run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(path)]).stdout
        tags = {k.lower(): str(v).lower() for k, v in ((json.loads(out).get("format") or {}).get("tags") or {}).items()}
    except (OSError, ValueError, RuntimeError):
        return ""
    if tags.get("major_brand", "").startswith("xavc") or "sony" in tags.get("make", "") + tags.get("encoder", ""):
        return "sony"
    if tags.get("com.apple.quicktime.make") == "apple" or "iphone" in tags.get("com.apple.quicktime.model", ""):
        return "apple"
    return ""


# ---------------------------------------------------------------- matching camera B's colour to camera A

def _frame(path: Path, t: float, w: int = 640):
    import numpy as np
    v = probe(path)
    h = max(2, round(w * v.height / max(1, v.width) / 2) * 2)
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(path), "-frames:v", "1",
                          "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(out, np.uint8).reshape(h, w, 3) if len(out) == w * h * 3 else None


def _skin(rgb) -> "np.ndarray | None":
    """Mean R, G, B of the middle of the face (cheeks, nose), or None when no face is found."""
    import numpy as np
    from .reframe import detect
    gray = (rgb @ np.array([0.299, 0.587, 0.114])).astype(np.uint8)
    f = detect(gray, None)
    if not f:
        return None
    cx, cy, fh = f
    h, w = gray.shape
    half = max(2, int(fh * h * 0.18))
    x, y = int(cx * w), int(cy * h)
    patch = rgb[max(0, y - half):y + half, max(0, x - half):x + half].reshape(-1, 3).astype(np.float32)
    patch = patch[(patch.max(1) < 250) & (patch.min(1) > 8)]      # no clipped highlights or black
    return patch.mean(0) if len(patch) > 50 else None


def _clothes(rgb) -> "np.ndarray | None":
    """Median R, G, B of the lit part of the host's top (below the face): the second colour both cameras share."""
    import numpy as np
    from .reframe import detect
    gray = (rgb @ np.array([0.299, 0.587, 0.114])).astype(np.uint8)
    f = detect(gray, None)
    if not f:
        return None
    cx, cy, fh = f
    h, w = gray.shape
    fp = fh * h
    x, y = cx * w, cy * h
    p = rgb[int(min(h, y + 1.25 * fp)):int(min(h, y + 1.9 * fp)), int(max(0, x - 0.45 * fp)):int(min(w, x + 0.35 * fp))]
    p = p.reshape(-1, 3).astype(np.float32)
    if len(p) < 200:
        return None
    lum = p.mean(1)
    p = p[(lum >= np.percentile(lum, 55)) & (lum <= np.percentile(lum, 90)) & (p.max(1) < 252)]
    return np.median(p, 0) if len(p) > 50 and np.median(p) > 40 else None


def fit_look(skin_a, skin_b, top_a, top_b) -> "np.ndarray | None":
    """The 3x3 colour matrix (saturation, then a gain per channel) that best takes camera B's skin AND clothes
    to camera A's. One gain per channel can't do both when B is simply more saturated (a phone next to a
    camera): it fixes the face and turns a grey sweater blue. None when even this doesn't fit well."""
    import numpy as np
    B = np.array([skin_b, top_b], float)
    A = np.array([skin_a, top_a], float)
    w = np.array([1.0, 1.0])[:, None]
    lum = np.array([0.299, 0.587, 0.114])
    best = None
    for s in np.arange(0.55, 1.21, 0.01):
        m = s * np.eye(3) + (1 - s) * np.tile(lum, (3, 1))
        x = B @ m.T
        g = np.clip((w * A * x).sum(0) / (w * x * x).sum(0), 0.75, 1.3)
        err = float(np.abs(x * g - A).max()) + 4 * abs(1 - s)      # the smallest change that does the job
        if best is None or err < best[0]:
            best = (err, np.diag(g) @ m, float(np.abs(x * g - A).max()))
    return best[1] if best[2] < 16 else None


MAX_TINT = 0.025    # most a colour channel may move against the others when matching camera B
                    # (0.06 left the first studio test's grey sweater visibly blue on the iPhone)


def match_shadows(la, lb) -> str:
    """A curve that sets camera B's shadows as deep as camera A's, or "". la, lb: each camera's dark level (0-255).
    A phone lifts its shadows, so the same black curtain reads grey next to the main camera. Skin and clothes,
    which sit above 40% brightness, don't move."""
    if lb < 6 or lb <= la * 1.2:
        return ""
    x = min(0.18, max(0.06, lb / 255 * 1.3))
    return f"curves=all='0/0 {x:.3f}/{x * max(0.55, la / lb):.3f} 0.4/0.385 0.6/0.6 1/1'"


def color_match(a: Path, b: Path, offset: float, log=print, samples: int = 8) -> str:
    """A filter that brings camera B's colour (white balance and brightness) to camera A's.

    Two different cameras (a Sony and an iPhone, say) see the same face in different colours, and a cut
    between them shows it. This compares the host's face on both cameras at the same moments (B time = A time
    + offset) and returns per-channel gains for B, or "" when they already match or no face is found."""
    import numpy as np
    va, vb = probe(a), probe(b)
    lo, hi = max(0.0, -offset) + 5, min(va.duration, vb.duration - offset) - 5
    if hi - lo < 10:
        return ""
    ratios, tops, darks = [], [], []
    for t in np.linspace(lo, hi, samples + 2)[1:-1]:
        fa, fb = _frame(a, t), _frame(b, t + offset)
        if fa is not None and fb is not None:
            darks.append([float(np.percentile(np.asarray(x, dtype=float).mean(axis=2), 30)) for x in (fa, fb)])
        sa, sb = (_skin(fa) if fa is not None else None), (_skin(fb) if fb is not None else None)
        if sa is not None and sb is not None and sb.min() > 1:
            ratios.append(sa / sb)
            ca, cb = _clothes(fa), _clothes(fb)
            if ca is not None and cb is not None:
                tops.append((sa, sb, ca, cb))
    if len(ratios) < 3:
        log("  ! couldn't compare the two cameras' colour (the face wasn't found on both): camera B is as filmed")
        return ""
    if len(tops) >= 3:                 # skin and clothes both seen on both cameras: match the two together
        m = fit_look(*(np.median([x[k] for x in tops], 0) for k in range(4)))
        if m is not None:
            if np.abs(m - np.eye(3)).max() < 0.03:
                log("  camera B's colour already matches camera A")
                return ""
            log("  camera B's colour matched to camera A on skin and clothes")
            deep = match_shadows(*np.median(np.array(darks), 0)) if len(darks) >= 3 else ""
            return "colorchannelmixer=" + ":".join(
                f"{o}{i}={m[a][b]:.3f}" for a, o in enumerate("rgb") for b, i in enumerate("rgb")) + (deep and "," + deep)
    g = np.median(np.array(ratios), 0)
    # brightness may move freely (within reason), colour only a little: a face lit by a coloured light on one
    # side reads as a colour difference, and pulling the whole picture to cancel it tints everything else
    # (on the first studio test a red tube by camera B turned a grey sweater blue at blue x1.24)
    w = np.array([0.299, 0.587, 0.114])
    luma, tint = float(np.clip(g @ w, 0.8, 1.25)), g / max(1e-6, float(g @ w))
    for _ in range(4):                      # clip the tint, keeping it brightness-neutral
        tint = np.clip(tint, 1 - MAX_TINT, 1 + MAX_TINT)
        tint = tint / float(tint @ w)
    g = luma * tint
    if np.abs(g - 1).max() < 0.03:
        log("  camera B's colour already matches camera A")
        return ""
    log(f"  camera B's colour matched to camera A (red x{g[0]:.2f}, green x{g[1]:.2f}, blue x{g[2]:.2f})")
    return f"colorchannelmixer=rr={g[0]:.3f}:gg={g[1]:.3f}:bb={g[2]:.3f}"


def room_look(look: str) -> str:
    """Camera B's look for a shot that shows the room: skin and clothes still match camera A, but its shadows stay
    as filmed (matching them to a camera facing a dark wall hides the very place that's being shown)."""
    return look.split(",")[0] if look.startswith("colorchannelmixer=") else look


# ---------------------------------------------------------------- HDR / log footage

HDR_TRANSFERS = {"arib-std-b67": "HLG", "smpte2084": "HDR10/Dolby Vision (PQ)"}


def color_info(path: Path) -> dict:
    """The video's colour tags: transfer, primaries, pixel format."""
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=color_transfer,color_primaries,color_space,pix_fmt", "-of", "json", str(path)]).stdout
    s = (json.loads(out).get("streams") or [{}])[0]
    return {k: s.get(k, "") for k in ("color_transfer", "color_primaries", "color_space", "pix_fmt")}


def footage_kind(path: Path) -> tuple[str, str]:
    """("sdr" | "hdr" | "log?", what to tell the team)."""
    c = color_info(path)
    if c["color_transfer"] in HDR_TRANSFERS:
        return "hdr", (f"{path.name} is HDR ({HDR_TRANSFERS[c['color_transfer']]}). The engine tone-maps it to "
                       "normal video, which takes extra time. Next time: turn HDR off in the camera settings.")
    if c["color_primaries"] == "bt2020" and c["color_transfer"] not in ("bt709", "bt2020-10", "bt2020-12", ""):
        return "log?", (f"{path.name} has wide-gamut colour tags ({c['color_transfer'] or 'unknown'} transfer): "
                        "if it's Log footage (Apple Log, S-Log3), it will look flat and grey. Record in Rec.709/SDR.")
    return "sdr", ""


# mobius keeps normal-brightness skin and walls where they were (hable came out ~35% darker on a test)
TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=0,"
           "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


def sdr_copy(path: Path, work: Path, log=print) -> Path:
    """HDR camera files (iPhone HDR is on by default) come out washed out or dark when they're cut,
    captioned and encoded as normal video. Make a tone-mapped SDR copy once and use that instead.
    SDR files are returned unchanged. The copy is cached by name, size and date."""
    kind, note = footage_kind(path)
    if note:
        log(f"  ! {note}")
    if kind != "hdr":
        return path
    st = path.stat()
    out = work / "sdr" / f"{path.stem}-{st.st_size}-{int(st.st_mtime)}-{text_key(TONEMAP)}.mp4"
    if out.exists() and out.stat().st_size > 0:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    log(f"  making a normal (SDR) copy of {path.name} for editing...")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-map", "0:v:0", "-map", "0:a?",
         "-vf", TONEMAP, "-c:v", "libx264", "-preset", "fast", "-crf", "14",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
         "-c:a", "copy", "-movflags", "+faststart", str(tmp)])
    tmp.replace(out)
    return out
