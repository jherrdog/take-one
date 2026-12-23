"""Small wrappers around ffmpeg/ffprobe."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Homebrew's plain "ffmpeg" lost libass and freetype in 2025 (no captions, no text), so the engine
# prefers the keg-only "ffmpeg-full" when it's there. setup (make-clips.sh in Take One) installs it when it's missing.
for _full in ("/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin"):
    if os.path.exists(os.path.join(_full, "ffmpeg")):
        if not os.environ.get("PATH", "").startswith(_full):
            os.environ["PATH"] = _full + os.pathsep + os.environ.get("PATH", "")
        break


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


def at_once(jobs: list) -> None:
    """Run these no-argument jobs a few at a time (each is one ffmpeg render). Three at once was the fastest on a
    15-core Mac; small computers do one at a time. The first error stops the rest and is raised."""
    with ThreadPoolExecutor(max(1, min(3, (os.cpu_count() or 1) // 4))) as pool:
        running = [pool.submit(j) for j in jobs]
        try:
            for f in running:
                f.result()
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise


def decode_args(v: "VideoInfo") -> list[str]:
    """Read 4K on a Mac's video chip: same pixels, sooner. Smaller video is no faster that way."""
    return ["-hwaccel", "videotoolbox"] if sys.platform == "darwin" and max(v.width, v.height) >= 2560 else []


@dataclass
class VideoInfo:
    path: Path
    width: int          # as displayed (rotation applied)
    height: int
    fps: float
    duration: float
    has_audio: bool
    has_video: bool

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


def gray_frames(path: Path, start: float, dur: float, fps: float, width: int = 480):
    """Yield (t, gray frame) sampled at `fps` between start and start+dur."""
    need("ffmpeg")
    info = probe(path)
    h = int(round(width / info.aspect / 2) * 2) or width
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{max(0, start):.3f}", "-t", f"{dur:.3f}", "-i", str(path),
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
    out = work / "sdr" / f"{path.stem}-{st.st_size}-{int(st.st_mtime)}.mp4"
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
