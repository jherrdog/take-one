"""Find the two phone videos that go with a Take One take.

When the host films an episode, the cameras are two iPhones (A at eye level, B off to the side, Blackmagic
Camera app), and Take One on the Mac records the screen and the MV7+ mic. So a take folder in the
episode's Raw folder has no camera file: the picture is on the phones.

Where the phone videos can be, in order:
  1. loose in the episode's Raw folder (next to the take folder), where they belong
  2. ~/Downloads (where AirDrop puts them) and the top of ~/Movies; these are moved into Raw

Which ones belong to this take: their recording start (the video's creation time) is from 30 minutes
before the take started to 5 minutes after. Videos with no creation time are only used from Raw.

Which is A: Blackmagic Camera names clips by camera letter (A001_..., B001_...); otherwise a name with
"a-cam", "main", "front" or "side", "b-cam"; otherwise the longest video (A rolls first, so it runs
longest).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
from pathlib import Path

VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv"}
BEFORE = dt.timedelta(minutes=30)
AFTER = dt.timedelta(minutes=5)


def _meta(p: Path) -> tuple[dt.datetime | None, float]:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags",
                              "-of", "json", str(p)], capture_output=True, text=True, timeout=60).stdout
        fmt = json.loads(out).get("format", {})
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, 0.0
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    raw = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")
    when = None
    raw = (raw or "").split(";")[0].strip()          # ffmpeg 9 joins a repeated tag with ";": the first one
    if raw:
        try:
            when = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            when = None
    return when, float(fmt.get("duration") or 0)


def _take_start(info: dict) -> dt.datetime | None:
    d = info.get("date")
    if isinstance(d, str):
        try:
            t = dt.datetime.fromisoformat(d.replace("Z", "+00:00"))
            return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            return None
    if isinstance(d, (int, float)):        # Swift's default: seconds since 2001-01-01
        return dt.datetime(2001, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=d)
    return None


def camera_rank(p: Path, duration: float) -> tuple:
    """Sort key: camera A first."""
    n = p.stem.lower()
    m = re.match(r"^([a-z])\d{3}_", n)                 # Blackmagic Camera: A001_..., B001_...
    if m:
        return (0, ord(m.group(1)), -duration)
    if any(k in n for k in ("cam-a", "cama", "a-cam", "acam", "camera a", "camera-a", "main", "front", "cam1")):
        return (1, 0, -duration)
    if any(k in n for k in ("cam-b", "camb", "b-cam", "bcam", "camera b", "camera-b", "side", "angle", "cam2", "wide")):
        return (1, 1, -duration)
    return (2, 0, -duration)


def _loose_videos(d: Path) -> list[Path]:
    if not d.is_dir():
        return []
    return [p for p in d.iterdir() if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in VIDEO_EXT]


def find(take_dir: Path, info: dict, look_elsewhere: bool = True, log=print) -> list[Path]:
    """The phone videos for this take, camera A first. Moves ones found in Downloads/Movies into Raw."""
    raw = take_dir.parent
    start = _take_start(info)
    own = {info.get("screenFile"), info.get("cameraFile"), info.get("previewFile")}

    def fits(when: dt.datetime | None) -> bool:
        return start is None or when is None or (start - BEFORE <= when <= start + AFTER)

    found: list[tuple[Path, float]] = []
    for p in _loose_videos(raw):
        if p.name in own:
            continue
        when, dur = _meta(p)
        if fits(when):
            found.append((p, dur))
    if look_elsewhere and start is not None:
        home = Path.home()
        for d in (home / "Downloads", home / "Movies"):
            for p in _loose_videos(d):
                when, dur = _meta(p)
                if when is None or not fits(when) or dur < 20:
                    continue
                dest = raw / p.name
                if dest.exists():
                    continue
                try:
                    shutil.move(str(p), str(dest))
                    log(f"  moved {p.name} from {d.name} into the episode's Raw folder")
                    found.append((dest, dur))
                except OSError as exc:
                    log(f"  found {p.name} in {d.name} but couldn't move it ({exc}); using it where it is")
                    found.append((p, dur))
    found.sort(key=lambda x: camera_rank(*x))
    return [p for p, _ in found]
