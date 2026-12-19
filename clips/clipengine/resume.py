"""Finish episodes that were interrupted (the computer slept, restarted, crashed or lost power mid-run).

    python -m clipengine.resume [--dry-run]

Runs every 30 minutes in the background on an installed studio (and once at login). An episode is picked up
only when its run-status.json says a step was "working" and no run is alive for it (no live .run.lock).
Episodes that are waiting for a person (the video, Claude's plans, the approval) are never touched, and
each episode gets at most 3 automatic tries, so a step that keeps failing stops and says why instead.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .run import Lock, now
from .studio import CURRENT as STUDIO

MAX_TRIES = 3


def interrupted(folder: Path) -> list[Path]:
    out = []
    if not folder.is_dir():
        return out
    for ep in sorted(p for p in folder.iterdir() if p.is_dir()):
        try:
            st = json.loads((ep / "run-status.json").read_text())
        except (OSError, ValueError):
            continue
        stopped = st.get("state") == "failed" and st.get("error_kind") == "stopped"
        if (st.get("state") != "working" and not stopped) or Lock(ep).holder():
            continue
        if st.get("resumes", 0) >= MAX_TRIES:
            continue
        out.append(ep)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.resume", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    eps = interrupted(STUDIO.show_folder)
    for ep in eps:
        print(f"{ep.name}: was interrupted; picking it up")
        if a.dry_run:
            continue
        sf = ep / "run-status.json"
        st = json.loads(sf.read_text())
        st["resumes"] = st.get("resumes", 0) + 1
        st["resumed_at"] = now()
        sf.write_text(json.dumps(st, indent=1))
        cmd = [sys.executable, "-m", "clipengine.run", str(ep), "--no-look"]
        if sys.platform == "darwin":
            cmd = ["caffeinate", "-i", "-s"] + cmd           # don't let the Mac sleep in the middle again
        subprocess.run(cmd, cwd=Path(__file__).resolve().parent.parent)
    if not eps:
        print("Nothing was interrupted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
