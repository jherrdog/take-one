"""Send finished videos to the team's drive (an SSD) whenever it's plugged in, and ask where when it isn't.

    python -m clipengine.deliver "<episode folder>"          copy its finished videos now (asks where if needed)
    python -m clipengine.deliver --to "/Volumes/SSD/Videos"  set where finished videos go (a drive is followed by
                                                             its name, so it works whenever that drive is plugged in)
    python -m clipengine.deliver --choose                    pick that place in a window (Mac)
    python -m clipengine.deliver --auto                      what the background helper runs: copies every finished
                                                             episode that's waiting, if the drive is plugged in
    python -m clipengine.deliver --status                    where finished videos go, and what's waiting

What goes: the finished episode, cold open, shorts and their covers, subtitles, chapters, thumbnail,
podcast MP3 and the publish kit, into "<place>/<show>/<episode>/". Only new or changed files are copied;
nothing there is ever deleted. The episode folders on this computer stay where they are, so the apps
and the approval page keep working when the drive is unplugged. Once a finished episode is safely on the
drive, its in-between renders (Clips/.work, often 4-6 GB) are removed from this computer: every finished
file is kept, a re-run makes them again, and the camera copy the edit is made from stays.

When an episode is finished: if the drive is plugged in, it's copied at once. If it isn't, a window asks
"Choose a folder" (copy there this time) or "Wait for the drive" (the background helper copies it the
next time the drive is plugged in, within 30 minutes). With no place set yet, the window asks for one
and remembers it.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .studio import CURRENT

DATA = Path.home() / ".config" / "take-one-studio"
CONF = DATA / "deliver-to.json"
MARK = ".delivered.json"
VOLUMES = Path(os.environ.get("CLIPENGINE_TEST_VOLUMES") or "/Volumes")   # tests stand in a fake /Volumes
MEDIA = {".mp4", ".mov", ".jpg", ".png", ".srt", ".mp3", ".txt", ".md", ".fcpxml"}


# ---------------------------------------------------------------- where

def remembered() -> dict | None:
    try:
        return json.loads(CONF.read_text())
    except (OSError, ValueError):
        return None


def remember(place: Path) -> dict:
    """A place on a drive is kept as (drive name, folder on it), so it's found whenever that drive is plugged
    in, under whatever /Volumes path macOS gives it. Anywhere else is kept as a plain path."""
    place = place.expanduser().resolve()
    try:
        rel = place.relative_to(VOLUMES.resolve())
        conf = {"drive": rel.parts[0], "folder": str(Path(*rel.parts[1:])) if len(rel.parts) > 1 else ""}
    except (ValueError, IndexError):
        conf = {"path": str(place)}
    DATA.mkdir(parents=True, exist_ok=True)
    CONF.write_text(json.dumps(conf, indent=1))
    return conf


def describe(conf: dict | None) -> str:
    if not conf:
        return "not set yet"
    if conf.get("drive"):
        return f'the drive "{conf["drive"]}"' + (f', folder "{conf["folder"]}"' if conf.get("folder") else "")
    return conf["path"]


def target(conf: dict | None = None) -> Path | None:
    """The folder to copy into right now, or None when the drive isn't plugged in (or no place is set)."""
    conf = conf if conf is not None else remembered()
    if not conf:
        return None
    if conf.get("drive"):
        vol = VOLUMES / conf["drive"]
        if not os.path.ismount(vol) and not os.environ.get("CLIPENGINE_TEST_VOLUMES"):
            return None
        if not vol.is_dir():
            return None
        place = vol / conf.get("folder", "")
    else:
        place = Path(conf["path"])
        if not place.parent.exists():
            return None
    try:
        place.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return place if os.access(place, os.W_OK) else None


# ---------------------------------------------------------------- what

def finished_files(ep: Path) -> list[Path]:
    """Everything worth having on the drive: Episode/ and Publish/ in full (minus the approval record's
    working copies), plus the finished media at the top of Clips/ (shorts, cold open, covers, timeline)."""
    out = []
    for part in ("Episode", "Publish"):
        d = ep / part
        if d.is_dir():
            out += [f for f in d.rglob("*") if f.is_file() and not f.name.startswith(".")]
    c = ep / "Clips"
    if c.is_dir():
        out += [f for f in c.iterdir() if f.is_file() and f.suffix.lower() in MEDIA and not f.name.startswith(".")]
    return sorted(out)


def is_finished(ep: Path) -> bool:
    try:
        return json.loads((ep / "run-status.json").read_text()).get("state") == "ready"
    except (OSError, ValueError):
        return False


def waiting(ep: Path) -> bool:
    """Finished, and something in it is newer than its last copy to the drive."""
    if not is_finished(ep):
        return False
    try:
        at = json.loads((ep / MARK).read_text())["at"]
    except (OSError, ValueError, KeyError):
        return True
    return any(f.stat().st_mtime > at for f in finished_files(ep))


# ---------------------------------------------------------------- copy

def deliver(ep: Path, place: Path, log=print) -> Path:
    files = finished_files(ep)
    if not files:
        raise SystemExit(f"Nothing finished in {ep.name} yet.")
    dest = place / show_of(ep) / ep.name
    need = sum(f.stat().st_size for f in files)
    have = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) if dest.exists() else 0
    free = shutil.disk_usage(place).free
    if need - have > free:
        raise SystemExit(f"Not enough room on {place}: needs about {(need - have) / 1e9:.1f} GB more, "
                         f"{free / 1e9:.1f} GB free.")
    n = size = 0
    for f in files:
        rel = f.relative_to(ep)
        dst = dest / rel
        st = f.stat()
        if dst.exists() and dst.stat().st_size == st.st_size and int(dst.stat().st_mtime) >= int(st.st_mtime):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(".copying-" + dst.name)
        shutil.copy2(f, tmp)
        os.replace(tmp, dst)
        n += 1
        size += st.st_size
    (ep / MARK).write_text(json.dumps({"to": str(dest), "at": time.time(), "files": len(files)}, indent=1))
    log(f"Copied {n} new or changed file(s) ({size / 1e9:.1f} GB) to {dest}. Nothing there was deleted.")
    freed = clear_scratch(ep)
    if freed:
        log(f"Cleared {freed / 1e9:.1f} GB of in-between renders from this computer (Clips/.work).")
    return dest


def clear_scratch(ep: Path) -> int:
    """Remove a finished, delivered episode's in-between renders. Never while a run is going (its lock is
    there) or before the episode is finished. The camera copies the episode is edited from stay (an HDR
    camera's tone-mapped copy lives here: later edits, the thumbnail and the Final Cut timeline use it).
    Returns the bytes freed."""
    work = ep / "Clips" / ".work"
    if not work.is_dir() or not is_finished(ep) or (ep / ".run.lock").exists():
        return 0
    try:
        rep = json.loads((ep / "Clips" / "clips.json").read_text())
        keep = {Path(rep[k]).resolve() for k in ("source", "second_angle", "audio") if rep.get(k)}
    except (OSError, ValueError, TypeError, AttributeError):
        return 0      # can't tell which camera copies the edit uses: keep everything
    size = 0
    for f in sorted(work.rglob("*"), reverse=True):        # files first, then the folders they leave empty
        if f.is_file() and f.resolve() not in keep:
            size += f.stat().st_size
            f.unlink(missing_ok=True)
        elif f.is_dir() and not any(f.iterdir()):
            f.rmdir()
    if not any(work.iterdir()):
        work.rmdir()
    return size


# ---------------------------------------------------------------- asking (Mac)

def _osa(script: str, timeout: int = 3600) -> str | None:
    if sys.platform != "darwin" or os.environ.get("CLIPENGINE_NO_NOTIFY"):
        return None
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _q(s: str) -> str:
    """An AppleScript string literal."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def choose_folder(prompt: str) -> Path | None:
    got = _osa(f"POSIX path of (choose folder with prompt {_q(prompt)})")
    return Path(got) if got else None


def ask(ep: Path, conf: dict | None) -> Path | None:
    """The window when the place isn't there. Returns a folder to copy into now, or None (wait)."""
    if not conf:
        p = choose_folder(f"Where should finished videos go? ({ep.name} is ready.) Pick your SSD or a folder on it: "
                          "it's remembered, and used whenever that drive is plugged in.")
        if p:
            remember(p)
        return p
    msg = (f"{ep.name} is finished, but {describe(conf)} isn't plugged in.\n\nChoose another folder for this "
           "episode, or wait: it's copied by itself the next time the drive is plugged in.")
    btn = _osa(f'button returned of (display dialog {_q(msg)} buttons {{"Wait for the drive", "Choose a folder…"}} '
               'default button 2 with title "Finished videos" giving up after 3600)')
    if btn and btn.startswith("Choose"):
        return choose_folder(f"Where should {ep.name} go this time?")
    return None


def notify(title: str, text: str) -> None:
    _osa(f"display notification {_q(text)} with title {_q(title)}", timeout=20)


# ---------------------------------------------------------------- entry points

def after_run(ep: Path, log=print) -> None:
    """Called when an episode is finished. Never fails the run: a missing drive just means it waits."""
    conf = remembered()
    place = target(conf) or ask(ep, conf)
    if not place:
        log(f"Finished videos wait for {describe(conf)}: they're copied when it's plugged in.")
        return
    try:
        dest = deliver(ep, place, log)
        notify("Finished videos copied", f"{ep.name} → {dest}")
    except (SystemExit, OSError) as e:
        log(f"Couldn't copy the finished videos: {e}")
        notify("Finished videos not copied", str(e)[:180])


def auto(episodes: list[Path], log=print) -> int:
    place = target()
    if not place:
        return 0
    done = 0
    for ep in episodes:
        if waiting(ep):
            try:
                deliver(ep, place, log)
                done += 1
            except (SystemExit, OSError) as e:
                log(f"{ep.name}: {e}")
    if done:
        notify("Finished videos copied", f"{done} episode(s) copied to {place}")
    return done


def show_of(ep: Path) -> str:
    """The show folder's name on the drive: the folder the episode lives in (so two shows on one computer
    stay apart), or the studio's show name when that folder is just "Episodes"."""
    return CURRENT.show if ep.parent.name.lower() == "episodes" else ep.parent.name


def all_episodes() -> list[Path]:
    """Episodes of this studio's show, and of any other show kept beside it (e.g. ~/Movies/<another show>)."""
    f = CURRENT.show_folder
    shows = [f] + ([d for d in f.parent.iterdir() if d.is_dir() and d != f] if f.parent.is_dir() else [])
    return sorted(p for d in shows if d.is_dir() for p in d.iterdir()
                  if p.is_dir() and (p / "Raw").is_dir() and (p / "run-status.json").exists())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.deliver", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", nargs="?", type=Path)
    ap.add_argument("--to", type=Path, help="where finished videos go from now on (a drive is followed by its name)")
    ap.add_argument("--choose", action="store_true", help="pick that place in a window")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--ask", action="store_true", help="after a run: copy, or ask where if the drive isn't there")
    a = ap.parse_args(argv)
    if a.to or a.choose:
        p = a.to or choose_folder("Where should finished videos go? Pick your SSD or a folder on it.")
        if not p:
            return 2
        print(f"Finished videos go to {describe(remember(p))}.")
    if a.status:
        conf = remembered()
        print(f"Finished videos go to: {describe(conf)} ({'plugged in' if target(conf) else 'not plugged in'})")
        w = [e.name for e in all_episodes() if waiting(e)]
        print("Waiting to be copied: " + (", ".join(w) if w else "nothing"))
        return 0
    if a.auto:
        auto(all_episodes())
        return 0
    if a.episode:
        ep = a.episode.expanduser().resolve()
        if a.ask:
            after_run(ep)
            return 0
        place = target() or ask(ep, remembered())
        if not place:
            print(f"Not copied: {describe(remembered())} isn't plugged in. It's copied when it is, or run with --to.")
            return 2
        deliver(ep, place)
    return 0


if __name__ == "__main__":
    sys.exit(main())
