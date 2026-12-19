"""Back up the studio: its settings and every episode, to a drive or folder you choose.

    python -m clipengine.backup --to "/Volumes/Studio Backup"    first time: back up there, and remember it
    python -m clipengine.backup                                  back up again to the same place
    python -m clipengine.backup --auto                           what the background helper runs: only when that
                                                                 drive is plugged in and the last backup is 20 h old
    python -m clipengine.backup --status                         when the last backup was, and where

Copies <studio folder>/Settings and <studio folder>/Episodes into "<there>/Take One Studio Backup/". Each
run copies only what changed. Nothing in the backup is ever deleted: a file deleted in the studio stays
in the backup. Keys (the Upload-Post key, the update token) are NOT copied: they can be made again at the
service and shouldn't sit on a loose drive. Time Machine also covers the studio folder if it is on.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .studio import workspace

DATA = Path.home() / ".config" / "take-one-studio"
SKIP = {".run.lock", ".DS_Store"}
PARTS = ("Settings", "Episodes")


def _dest() -> Path | None:
    try:
        return Path((DATA / "backup-to").read_text().strip())
    except OSError:
        return None


def last() -> float | None:
    try:
        return float((DATA / "last-backup").read_text())
    except (OSError, ValueError):
        return None


def time_machine() -> float | None:
    """When Time Machine last finished a backup (Mac), or None."""
    if sys.platform != "darwin" or not shutil.which("tmutil"):
        return None
    try:
        p = subprocess.run(["tmutil", "latestbackup"], capture_output=True, text=True, timeout=20).stdout.strip()
        stamp = Path(p).name.split(".")[0]           # 2026-12-18-101500
        return time.mktime(time.strptime(stamp[:17], "%Y-%m-%d-%H%M%S"))
    except Exception:
        return None


def _copy(src: Path, dst: Path) -> tuple[int, int]:
    """Copy new and changed files from src into dst; never delete. Returns (files copied, bytes)."""
    n = size = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith(".building")]
        out = dst / Path(root).relative_to(src)
        out.mkdir(parents=True, exist_ok=True)
        for f in files:
            if f in SKIP or f.endswith(".part") or f.startswith(".tmp"):
                continue
            a, b = Path(root) / f, out / f
            st = a.stat()
            if b.exists() and b.stat().st_size == st.st_size and int(b.stat().st_mtime) >= int(st.st_mtime):
                continue
            tmp = b.with_name(".copying-" + f)
            shutil.copy2(a, tmp)
            os.replace(tmp, b)
            n += 1
            size += st.st_size
    return n, size


def run(to: Path, log=print) -> Path:
    ws = workspace()
    if not to.exists():
        raise SystemExit(f"Can't find {to}: plug in the backup drive (or pick another folder) and try again.")
    free = shutil.disk_usage(to).free
    need = sum(f.stat().st_size for p in PARTS if (ws / p).exists() for f in (ws / p).rglob("*") if f.is_file())
    target = to / "Take One Studio Backup"
    have = sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) if target.exists() else 0
    if need - have > free:
        raise SystemExit(f"Not enough room on {to}: needs about {(need - have) / 1e9:.0f} GB more, "
                         f"{free / 1e9:.0f} GB free. Use a bigger drive.")
    total = [0, 0]
    for p in PARTS:
        if (ws / p).exists():
            n, s = _copy(ws / p, target / p)
            total[0] += n
            total[1] += s
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "backup-to").write_text(str(to))
    (DATA / "last-backup").write_text(str(time.time()))
    log(f"Backed up to {target}: {total[0]} new or changed file(s), {total[1] / 1e9:.1f} GB.")
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.backup", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--to", type=Path, help="the drive or folder to back up to (remembered)")
    ap.add_argument("--auto", action="store_true", help="only if the drive is there and it's been 20 h")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args(argv)
    dest = a.to.expanduser() if a.to else _dest()
    if a.status:
        t, tm = last(), time_machine()
        print(f"Last backup: {time.ctime(t) if t else 'never'}" + (f" to {dest}" if dest else ""))
        print(f"Time Machine: {time.ctime(tm) if tm else 'not on, or never finished'}")
        return 0
    if not dest:
        if a.auto:
            return 0
        print("Where to? Plug in a drive and run:  studio backup --to \"/Volumes/<drive name>\"")
        return 2
    if a.auto and (not dest.exists() or (last() or 0) > time.time() - 20 * 3600):
        return 0
    run(dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
