"""Bring camera A's clips in from a Sony memory card (FX30, FX3, Alpha: XAVC files).

A Sony camera keeps its videos on the card in PRIVATE/M4ROOT/CLIP/ as C0001.MP4, C0002.MP4 ..., each with a
C0001M01.XML beside it that says when it was recorded and on which camera. When the card is in this computer
and an episode's Raw folder has no Sony clip yet, the clips from that recording are copied into Raw as
"CamA C0001.MP4" (so they are camera A by name too). The card is only read: nothing on it is changed or
deleted, so it stays the backup until the team formats it in the camera.

Which clips belong to the episode:
  * with other files already in Raw (the iPhone's video, the mic recording): the card clips recorded while
    those were rolling (from 15 minutes before they started to 15 minutes after they ended)
  * with an empty Raw: the card's newest recording session (clips less than 30 minutes apart)

    python -m clipengine.card "<episode folder>"      # copy now
    python -m clipengine.card --list                  # what's on the cards that are in
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
from pathlib import Path

CLIP_DIR = Path("PRIVATE/M4ROOT/CLIP")
SLACK = dt.timedelta(minutes=15)
SESSION_GAP = dt.timedelta(minutes=30)


def volumes() -> list[Path]:
    """Mounted drives: /Volumes on a Mac, /media and /run/media on Linux."""
    roots = [Path("/Volumes")]
    for base in (Path("/media"), Path("/run/media")):
        if base.is_dir():
            roots += [base] + [d for d in base.iterdir() if d.is_dir()]
    return [v for r in roots if r.is_dir() for v in r.iterdir() if v.is_dir()]


def cards(roots: list[Path] | None = None) -> list[Path]:
    """The CLIP folders of the Sony cards that are in."""
    return [v / CLIP_DIR for v in (roots if roots is not None else volumes()) if (v / CLIP_DIR).is_dir()]


def _started(clip: Path) -> dt.datetime | None:
    """When the clip started: the sidecar's CreationDate, else the file's own creation time."""
    side = clip.with_name(clip.stem + "M01.XML")
    raw = None
    if side.exists():
        m = re.search(r'<CreationDate\s+value="([^"]+)"', side.read_text(errors="ignore"))
        raw = m and m[1]
    if not raw:
        try:
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=creation_time", "-of",
                                  "csv=p=0", str(clip)], capture_output=True, text=True, timeout=60).stdout.strip()
            raw = out.split(";")[0].strip(' "') or None       # ffmpeg 9 joins a repeated tag with ";"
        except (OSError, subprocess.SubprocessError):
            raw = None
    if not raw:
        return None
    try:
        when = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.astimezone()      # no zone: the camera's clock is this computer's


def _length(p: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                             capture_output=True, text=True, timeout=60).stdout
        return float(out or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def clips(card: Path) -> list[dict]:
    """The card's videos, oldest first: {path, start, end, size}."""
    out = []
    for p in sorted(card.iterdir()):
        if p.suffix.lower() == ".mp4" and not p.name.startswith("."):
            start = _started(p)
            if start:
                out.append({"path": p, "start": start, "end": start + dt.timedelta(seconds=_length(p)),
                            "size": p.stat().st_size})
    return sorted(out, key=lambda c: c["start"])


def _span(raw: Path) -> tuple[dt.datetime, dt.datetime] | None:
    """When the other files in Raw were rolling (by their own recording times), or None."""
    from .phones import _meta
    spans = []
    for p in raw.iterdir():
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in {".mov", ".mp4", ".m4v", ".wav", ".m4a"}:
            when, length = _meta(p)
            if when:
                spans.append((when, when + dt.timedelta(seconds=length)))
    if not spans:
        return None
    return min(s for s, _ in spans), max(e for _, e in spans)


def pick(all_clips: list[dict], span: tuple[dt.datetime, dt.datetime] | None) -> list[dict]:
    """The clips that belong to this recording (see the top of this file)."""
    if not all_clips:
        return []
    if span:
        a, b = span[0] - SLACK, span[1] + SLACK
        return [c for c in all_clips if c["start"] < b and c["end"] > a]
    session = [all_clips[-1]]
    for c in reversed(all_clips[:-1]):
        if session[0]["start"] - c["end"] > SESSION_GAP:
            break
        session.insert(0, c)
    return session


def has_sony(raw: Path) -> bool:
    from .media import camera_make
    return any(p.is_file() and p.suffix.lower() == ".mp4" and camera_make(p) == "sony" for p in raw.iterdir())


def bring_in(raw: Path, log=print, roots: list[Path] | None = None) -> list[Path]:
    """Copy this recording's clips from the Sony card(s) into Raw (only when Raw has no Sony clip yet)."""
    found = cards(roots)
    if not found or has_sony(raw):
        return []
    span = _span(raw)
    want = [c for card in found for c in pick(clips(card), span)]
    if not want:
        if span:
            near = min((c for card in found for c in clips(card)), default=None,
                       key=lambda c: abs((c["start"] - span[0]).total_seconds()))
            gap = (near["start"] - span[0]).total_seconds() / 3600 if near else 0
            log("  ! a Sony card is in, but none of its clips were recorded with the files in Raw: nothing copied."
                + (f" Its closest clip, {near['path'].name}, says it was recorded {abs(gap):.1f} hours "
                   f"{'after' if gap > 0 else 'before'} them: if that's the same recording, the camera's clock is "
                   "wrong (set the date, time and time zone in the camera's menu)." if near else ""))
        return []
    need = sum(c["size"] for c in want)
    free = shutil.disk_usage(raw).free
    if free < need * 1.1:
        raise SystemExit(f"Camera A's clips on the card need {need / 1e9:.0f} GB and this computer has "
                         f"{free / 1e9:.0f} GB free. Fix: free up space, then run it again (the card is untouched).")
    made = []
    for c in want:
        dest = raw / f"CamA {c['path'].name}"
        if dest.exists() and dest.stat().st_size == c["size"]:
            made.append(dest)
            continue
        log(f"  copying camera A's {c['path'].name} ({c['size'] / 1e9:.1f} GB) from the card into Raw...")
        part = dest.with_name(dest.name + ".part")
        shutil.copyfile(c["path"], part)
        if part.stat().st_size != c["size"]:
            part.unlink()
            raise SystemExit(f"Copying {c['path'].name} from the card came out the wrong size. Fix: check the card "
                             "reader, then run it again (the card is untouched).")
        part.replace(dest)
        side = c["path"].with_name(c["path"].stem + "M01.XML")
        if side.exists():
            shutil.copyfile(side, raw / f"CamA {side.name}")
        made.append(dest)
    log(f"  camera A: {len(made)} clip(s) from the Sony card are in Raw (the card is unchanged)")
    return made


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.card", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", nargs="?", help="the episode folder (its Raw folder gets the clips)")
    ap.add_argument("--list", action="store_true", help="list the clips on the cards that are in")
    a = ap.parse_args(argv)
    if a.list or not a.episode:
        found = cards()
        if not found:
            print("No Sony card is in this computer.")
        for card in found:
            print(f"{card.parents[2].name}:")
            for c in clips(card):
                print(f"  {c['path'].name}  {c['start']:%Y-%m-%d %H:%M}  {(c['end'] - c['start']).seconds // 60} min  "
                      f"{c['size'] / 1e9:.1f} GB")
        return 0
    raw = Path(a.episode).expanduser() / "Raw"
    raw.mkdir(parents=True, exist_ok=True)
    made = bring_in(raw)
    if not made:
        print("Nothing copied: " + ("Raw already has camera A's Sony clip." if has_sony(raw)
                                    else "no Sony card with matching clips is in this computer."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
