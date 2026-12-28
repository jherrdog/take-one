"""Drop a video in, get a "Ready to approve" ping: the Mac's background helper.

Take One installs this as a login helper (install-watch.sh, a LaunchAgent). macOS runs it whenever
~/Downloads, the top of ~/Movies or the show folder changes, and every 10 minutes anyway. Each time:

  1. A new phone video in ~/Downloads (AirDrop) or the top of ~/Movies (fresh, at least a minute long,
     finished copying) is filed into the Raw folder of the episode the host is working on: the one the
     approval screen last sent to Take One ("Record with Take One"). With no such episode it is left where it is
     and the host gets one ping saying so.
  2. Any episode with something new to do (a recording nobody has run yet, Claude's plans just arrived,
     a waiting step) gets `clipengine.run`, one episode at a time. That pings once when the transcript
     is ready for Claude and once when everything is ready to approve. Nothing is ever posted.

Only episodes that got a recording after the helper was installed run by themselves, so old folders are
never re-rendered by surprise. `python -m clipengine.watch --once` runs one pass by hand.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import run as runner

from .studio import CURRENT as _STUDIO
SHOW = _STUDIO.show_folder
SUPPORT = Path.home() / "Library" / "Application Support" / "Take One"
STATE = SUPPORT / "watch-state.json"
HANDOFF = SUPPORT / "episode.json"          # written by the approval screen's "Record with Take One"
SETTLE = 120                 # seconds the plans must have been left alone before a run starts
PLANS = ("Clips/moments.json", "Clips/coldopen.json", "Clips/episode.json", "Publish/publish-plan.json")
HOLD = "HOLD.txt"            # a file by this name in an episode folder: the helper leaves that folder alone
SKIP_DIRS = {"Recordings", "Brand", "Leftovers", "Leftovers - safe to delete"}


def load_state() -> dict:
    try:
        s = json.loads(STATE.read_text())
    except (OSError, ValueError):
        s = {}
    s.setdefault("installed", time.time())
    s.setdefault("seen", [])
    s.setdefault("told", [])
    return s


def save_state(s: dict) -> None:
    SUPPORT.mkdir(parents=True, exist_ok=True)
    s["seen"], s["told"] = s["seen"][-200:], s["told"][-200:]
    STATE.write_text(json.dumps(s, indent=1))


def current_episode() -> Path | None:
    """The episode folder the approval screen last handed to Take One, if it is still there."""
    for f in (HANDOFF, SUPPORT / "episode-current.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        folder = d.get("folder") or (str(Path(d["raw"]).parent) if d.get("raw") else None)
        if folder and Path(folder).expanduser().is_dir():
            return Path(folder).expanduser()
    return None


def remember_episode(root: Path) -> None:
    """Take One deletes episode.json once it picks it up, so keep our own copy of the last one."""
    SUPPORT.mkdir(parents=True, exist_ok=True)
    (SUPPORT / "episode-current.json").write_text(json.dumps({"folder": str(root), "at": time.time()}))


def file_new_videos(state: dict, log=print) -> list[Path]:
    """Move fresh phone videos into the current episode's Raw. Returns the episodes that got one."""
    ep = current_episode()
    if ep is not None:
        remember_episode(ep)
    touched = []
    for p in runner.loose_phone_videos():
        key = f"{p.name}:{p.stat().st_size}"
        if key in state["seen"] or p.stat().st_mtime < state["installed"] - 3600:
            continue
        if not runner.settled(p):
            continue                          # still copying: next pass
        if ep is None:
            if key not in state["told"]:
                runner.notify("Got a new video: " + p.name,
                              f"Which episode? Open it in {_STUDIO.approve_app} and press Record with Take One, then it files itself.")
                state["told"].append(key)
            continue
        dest = ep / "Raw" / p.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            state["seen"].append(key)
            continue
        shutil.move(str(p), str(dest))
        state["seen"].append(key)
        log(f"filed {p.name} into {ep.name}/Raw")
        runner.notify("Filed " + p.name, f"It's in {ep.name}. Making the transcript now.")
        touched.append(ep)
    return touched


def episodes() -> list[Path]:
    if not SHOW.is_dir():
        return []
    return [d for d in sorted(SHOW.iterdir()) if d.is_dir() and d.name not in SKIP_DIRS and (d / "Raw").is_dir()]


def wants_run(root: Path, state: dict) -> bool:
    if (root / HOLD).exists():
        return False
    st = root / "run-status.json"
    if st.exists():
        try:
            s = json.loads(st.read_text())
        except ValueError:
            return True
        if s.get("state") == "waiting":
            return True                           # maybe the video or Claude's plans are in now
        if s.get("state") == "ready":           # anything newer than the last run? (new plans, new take)
            made = st.stat().st_mtime
            ins = [root / "Clips" / n for n in ("moments.json", "coldopen.json", "episode.json")]
            ins += [root / "Publish" / "publish-plan.json"]
            return any(p.exists() and p.stat().st_mtime > made + 2 for p in ins)
        if s.get("state") == "working":         # a run that the Mac cut short (sleep, restart)
            return time.time() - st.stat().st_mtime > 6 * 3600
        return False                              # failed: wait for a person (a fix, or Make everything)
    raw = root / "Raw"
    newest = max((p.stat().st_mtime for p in raw.iterdir() if not p.name.startswith(".")), default=0)
    return newest > state["installed"]


def unsettled(root: Path, now: float | None = None) -> float:
    """Seconds until this episode's plans have been left alone for SETTLE (0 = they have). Somebody saving plans
    one after another, or still working on one, must not set off a long run on the first save."""
    now = time.time() if now is None else now
    last = max((p.stat().st_mtime for p in (root / n for n in PLANS) if p.exists()), default=0.0)
    return min(float(SETTLE), max(0.0, last + SETTLE - now))


def one_pass(log=print) -> int:
    SUPPORT.mkdir(parents=True, exist_ok=True)
    lock = open(SUPPORT / "watch.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                  # a pass is already running (a long render)
    state = load_state()
    file_new_videos(state, log)
    save_state(state)
    status = 0
    for root in episodes():
        while wants_run(root, state) and unsettled(root) > 0:
            time.sleep(unsettled(root) + 0.5)
        if wants_run(root, state):              # asked again: a hold may have been put there meanwhile
            log(f"running {root.name}")
            status = max(status, runner.run(root, os.environ.get("CLIPENGINE_MODEL", "large-v3-turbo"),
                                            sys.executable, look_elsewhere=False))
    from . import deliver
    deliver.auto([e for e in deliver.all_episodes() if not (e / HOLD).exists()], log)      # finished videos that waited for the drive (SSD)
    return status


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.watch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true", help="one pass (what the LaunchAgent does)")
    ap.parse_args(argv)
    one_pass()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
