"""Make everything for one episode, on this Mac, in one go.

    python -m clipengine.run "<Episode folder>"          (Mac: make-everything.sh, bundled in Take One)

<Episode folder> is the show folder (<studio show_folder>/<Episode>/ with Raw, Clips, Episode,
Publish). Each step only runs when its inputs are newer than what it made last time, so running this
again just picks up where it stopped:

  1. the recording: a Take One take folder in Raw (the phones are found by the clip engine), else the
     biggest video in Raw, else the newest phone video in ~/Downloads or the top of ~/Movies (moved into Raw)
  2. transcript (Clips/transcript.json)
  3. Claude's plans: Clips/moments.json (the shorts), Clips/coldopen.json, Clips/episode.json and
     Publish/publish-plan.json. Claude writes these from the transcript in the project (best), or the
     Claude API does the shorts if this Mac has a key. While any plan is missing this stops, says which
     ones in "<Episode>/WAITING FOR CLAUDE.md", and pings the host once; run it again when they are there.
  4. the shorts, 5. the cold open, 6. the full episode, 7. the publish kit (thumbnail included)
  8. one "Ready to approve" ping. Nothing is ever posted from here.

Progress is in <Episode>/run-status.json (the approval screen can show it) and <Episode>/run.log.
Exit codes: 0 ready to approve, 3 waiting (for the video or for Claude's plans), 1 a step failed (run-status.json
then says what happened and what to do, in plain words), 4 already being made by another run.
If the computer sleeps, crashes or loses power mid-step, the next run redoes that step (never trusts its half-made
file) and keeps everything finished before it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time

from .brand import APPROVE_APP
from pathlib import Path

VIDEO_EXT = {".mov", ".mp4", ".m4v"}
AUDIO_EXT = {".wav", ".m4a", ".mp3", ".aif", ".aiff", ".flac", ".caf"}
PLANS = {"moments": ("Clips", "moments.json", "the shorts (which moments, words on screen)"),
         "coldopen": ("Clips", "coldopen.json", "the cold open (which bites)"),
         "episode": ("Clips", "episode.json", "the full episode (title, cuts, chapters)"),
         "publish": ("Publish", "publish-plan.json", "the words for every platform")}
ENGINE = Path(__file__).resolve().parent.parent      # the folder with clipengine/ in it


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def notify(title: str, text: str) -> None:
    """A Mac notification for the host (his own Mac, nobody else). Quietly does nothing elsewhere."""
    if sys.platform != "darwin" or os.environ.get("CLIPENGINE_NO_NOTIFY"):
        return
    q = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(["osascript", "-e", f'display notification "{q(text)}" with title "{q(title)}" sound name "Glass"'],
                   capture_output=True, timeout=20)


class Run:
    def __init__(self, root: Path):
        self.root = root
        self.clips = root / "Clips"
        self.publish = root / "Publish"
        self.status_file = root / "run-status.json"
        self.logf = root / "run.log"
        try:
            self.status = json.loads(self.status_file.read_text())
        except (OSError, ValueError):
            self.status = {}
        self.status.setdefault("steps", {})

    def log(self, msg: str) -> None:
        print(msg, flush=True)
        with self.logf.open("a") as f:
            f.write(f"{now()}  {msg}\n")

    def save(self, state: str, **extra) -> None:
        self.status.update({"episode": self.root.name, "state": state, "at": now(), **extra})
        for k in [k for k in ("waiting_for", "error", "error_fix", "error_kind") if k not in extra]:
            self.status.pop(k, None)
        if state in ("ready", "waiting"):
            self.status.pop("resumes", None)
        tmp = self.status_file.with_suffix(".tmp")         # never a half-written status, even on power loss
        tmp.write_text(json.dumps(self.status, indent=1))
        os.replace(tmp, self.status_file)

    def step(self, name: str, cmd: list[str], ok_codes: tuple[int, ...] = (0,)) -> bool:
        # "running" stays in run-status.json until the step finishes: if the computer sleeps, crashes or
        # loses power, the next run sees it and redoes this step instead of trusting a half-made file
        self.status["steps"][name] = {"running": True, "at": now()}
        self.save("working", step=name)
        self.log(f"▸ {name}")
        t0 = time.time()
        start = self.logf.stat().st_size if self.logf.exists() else 0
        lock = self.root / ".run.lock"
        with self.logf.open("a") as f:
            p = subprocess.Popen(cmd, cwd=ENGINE, stdout=f, stderr=subprocess.STDOUT)
            try:                    # the step's own process is in the lock too: if this run is killed but the
                if lock.exists():   # step keeps going, no second run starts the same step beside it
                    lock.write_text(lock.read_text().splitlines()[0] + f"\n{p.pid}\n")
            except (OSError, IndexError):
                pass
            p.wait()
        mins = round((time.time() - t0) / 60, 1)
        self.status["steps"][name] = {"ok": p.returncode in ok_codes, "minutes": mins, "at": now()}
        if p.returncode not in ok_codes:
            with self.logf.open("rb") as f:
                f.seek(start)
                out = f.read().decode("utf-8", "replace")
            kind, what, fix = explain(out, p.returncode)
            self.log(f"  ✗ {name} failed after {mins} min. {what}")
            self.log(f"    What to do: {fix}")
            self.save("failed", step=name, error=what, error_fix=fix, error_kind=kind)
            return False
        self.log(f"  ✓ {name} ({mins} min)")
        return True

    def interrupted(self, name: str) -> bool:
        return bool(self.status["steps"].get(name, {}).get("running"))


# Plain-words explanations for the ways a step can fail. Order matters: the first match wins.
PROBLEMS = [
    ("disk", ("No space left on device", "ENOSPC", "Disk quota exceeded"),
     "The disk is full.",
     "Free up space (a one-hour 4K episode needs about 40-60 GB while it's being made), then run it again. "
     "Nothing is lost: it carries on from this step."),
    ("tools", ("ffmpeg: not found", "No such file or directory: 'ffmpeg'", "No such file or directory: 'ffprobe'",
               "command not found"),
     "A video tool is missing on this computer.",
     "Run: studio setup (it installs what's missing), then run this again."),
    ("video", ("moov atom not found", "Invalid data found when processing input", "End of file",
               "could not find codec parameters"),
     "A video file in Raw is damaged or wasn't copied completely.",
     "Copy the recording into Raw again from the camera or card (wait until the copy finishes), then run it again."),
    ("permission", ("Permission denied", "Operation not permitted", "Read-only file system"),
     "This computer didn't allow reading or writing a file.",
     "On a Mac: System Settings > Privacy & Security > Files and Folders (or Full Disk Access): allow Terminal "
     "and Claude. Make sure the episodes folder isn't on a locked or read-only drive."),
    ("network", ("huggingface.co", "Connection refused", "Temporary failure in name resolution",
                 "Could not resolve host", "Max retries exceeded", "timed out"),
     "It needed the internet (the speech model downloads once, about 1.6 GB) and couldn't reach it.",
     "Connect to the internet and run it again."),
    ("memory", ("MemoryError", "Cannot allocate memory", "Killed"),
     "The computer ran out of memory.",
     "Close other big apps (editors, browsers with many tabs) and run it again."),
    ("input", ("No such file or directory", "FileNotFoundError"),
     "A file it needed wasn't there.",
     "Check that the recording is in the episode's Raw folder and the plans are in Clips/ and Publish/, "
     "then run it again. If it happens again, make a problem report."),
]


def explain(output: str, code: int) -> tuple[str, str, str]:
    """(kind, what happened, what to do) for a failed step's output, in plain words."""
    for kind, needles, what, fix in PROBLEMS:
        if any(n in output for n in needles):
            # a crash that merely mentions a missing file is still an engine fault when there's a traceback
            if kind == "input" and "Traceback" in output and "FileNotFoundError" not in output:
                break
            return kind, what, fix
    if code < 0 or code in (137, 143):
        return ("stopped", "The step was stopped before it finished (the computer slept, restarted or it was cancelled).",
                "Run it again: it redoes only this step.")
    if "Traceback (most recent call last)" in output:
        return ("internal", "The engine itself hit an error. This isn't something you did.",
                "Make a problem report (studio report, or the button on the studio page) and send it to support.")
    return ("unknown", f"It stopped with code {code}; the details are in run.log.",
            "Run it again. If it fails the same way, make a problem report (studio report) and send it to support.")


def newest(paths) -> float:
    return max((p.stat().st_mtime for p in paths if p and p.exists()), default=0.0)


def stale(made: Path, *inputs: Path) -> bool:
    return not made.exists() or made.stat().st_mtime < newest(inputs)


def _videos(d: Path) -> list[Path]:
    if not d.is_dir():
        return []
    return [p for p in d.iterdir() if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in VIDEO_EXT]


def _duration(p: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                             capture_output=True, text=True, timeout=60).stdout
        return float(out.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def settled(p: Path, wait: float = 5.0) -> bool:
    """False while a file is still being copied in (AirDrop, Finder)."""
    try:
        a = p.stat().st_size
        time.sleep(wait)
        return a == p.stat().st_size and a > 0
    except OSError:
        return False


def loose_phone_videos(max_age_days: float = 3.0, min_seconds: float = 60.0) -> list[Path]:
    """Fresh, long-enough videos sitting in ~/Downloads (AirDrop) or the top of ~/Movies, newest first."""
    home = Path.home()
    cut = time.time() - max_age_days * 86400
    out = []
    for d in (home / "Downloads", home / "Movies"):
        for p in _videos(d):
            if p.stat().st_mtime >= cut and _duration(p) >= min_seconds:
                out.append(p)
    return sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)


def find_recording(root: Path, log=print, look_elsewhere: bool = True) -> Path | None:
    raw = root / "Raw"
    raw.mkdir(parents=True, exist_ok=True)
    takes = sorted([d for d in raw.iterdir() if d.is_dir() and (d / "take.json").exists()],
                   key=lambda d: d.stat().st_mtime)
    if takes:
        return takes[-1]                      # the clip engine finds the phone videos for a take
    vids = [p for p in _videos(raw) if _duration(p) >= 20]
    auds = [p for p in raw.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT and not p.name.startswith(".")]
    if len(vids) > 1 or (vids and len(auds) == 1):
        # a studio shoot: two cameras and/or a separate mic recording. Hand over the whole folder:
        # the engine picks camera A (the biggest file, or one named main/cam1), B, and the mic
        return raw
    if vids:
        return max(vids, key=lambda p: p.stat().st_size)
    if look_elsewhere:
        for p in loose_phone_videos():
            if not settled(p):
                continue
            dest = raw / p.name
            if dest.exists():
                continue
            shutil.move(str(p), str(dest))
            log(f"  moved {p.name} from {p.parent.name} into {root.name}/Raw")
            return dest
    return None


def plan_path(root: Path, key: str) -> Path:
    folder, name, _ = PLANS[key]
    return root / folder / name


def claude_moments(m: Path) -> bool:
    """moments.json with clips in it counts as a plan (Claude's, or the Claude API's)."""
    try:
        return bool(json.loads(m.read_text()).get("clips"))
    except (OSError, ValueError):
        return False


def write_plans(r: Run, missing: list[str], background: bool) -> str:
    """Claude writes the missing plans itself, where the studio has that on. Returns why it couldn't ("" = it did,
    or it wasn't asked). A failure is told right away, once per reason."""
    from . import plans
    last = r.status.get("auto_plans") or {}
    if not plans.due(r.status, background):
        return last.get("why", "")
    r.save("working", step="plans")
    r.log("▸ plans (Claude is reading the transcript)")
    t0 = time.time()
    try:
        plans.write(r.root, {k: plan_path(r.root, k) for k in missing}, r.log)
    except Exception as e:             # NoPlans says why in plain words; anything else mustn't stop the helper unseen
        why = "Claude tried to write the plans by itself and couldn't. " + (
            str(e) if isinstance(e, plans.NoPlans) else f"Something unexpected went wrong ({type(e).__name__}: {e}).")
        r.log(f"  ✗ {why}")
        r.status["auto_plans"] = {"tries": last.get("tries", 0) + 1, "at": time.time(), "why": why}
        if why != last.get("why"):
            notify("Claude couldn't plan " + r.root.name, why)
        return why
    mins = round((time.time() - t0) / 60, 1)
    r.status.pop("auto_plans", None)
    r.status["steps"]["plans"] = {"ok": True, "minutes": mins, "at": now()}
    r.log(f"  ✓ plans ({mins} min)")
    return ""


def outdated_plans(root: Path, last: dict[str, float]) -> dict[str, float]:
    """Plans that belong to another transcript ({key: when the file was written}): they name a sentence this one
    doesn't have, or were written before the recording was transcribed again (sentence 136 may be a different line
    now). When one is, so are the others that don't say which transcript they're from, until each is written again
    (`last` is what was found before)."""
    from .plans import fingerprint, sentences_named
    tjson = root / "Clips" / "transcript.json"

    def read(p: Path) -> dict:
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return {}

    now_, before = read(tjson).get("sentences"), read(tjson.with_name("transcript-before.json")).get("sentences")
    if not now_:
        return {}
    ids, again = {s["id"] for s in now_}, before is not None and before != now_

    written = {k: p.stat().st_mtime for k in ("moments", "coldopen", "episode") if (p := plan_path(root, k)).exists()}
    plans = {k: read(plan_path(root, k)) for k in written}
    unsigned = {k for k, plan in plans.items() if not plan.get("transcript")}
    out = {k for k in plans if k not in unsigned and plans[k]["transcript"] != fingerprint(now_)}
    out |= {k for k in unsigned if last.get(k) == written[k] or (again and written[k] < tjson.stat().st_mtime)}
    if not last and any(sentences_named(k, plans[k]) - ids for k in unsigned):
        out |= unsigned
    out |= {k for k in unsigned if sentences_named(k, plans[k]) - ids}
    return {k: written[k] for k in plans if k in out}


def waiting_note(root: Path, missing: list[str], why: str = "") -> Path:
    note = root / "WAITING FOR CLAUDE.md"
    lines = [f"# {root.name}: waiting for Claude's plans", "",
             *([why, ""] if why else []),
             "The transcript is done. Claude reads it and writes these, then the rest makes itself:", ""]
    lines += [f"- `{PLANS[k][0]}/{PLANS[k][1]}`: {PLANS[k][2]}" for k in missing]
    lines += ["", "In the project, say: **make the plans for " + root.name + "**.",
              "When they're in, it carries on by itself (or press Make everything again).", ""]
    note.write_text("\n".join(lines))
    return note


class Busy(Exception):
    pass


class Lock:
    """One run per episode at a time. A lock left by a crashed run (its process is gone) is taken over."""

    def __init__(self, root: Path):
        self.path = root / ".run.lock"

    def holder(self) -> int | None:
        """The live process holding this episode (the run, or a step it started), if any."""
        try:
            lines = self.path.read_text().splitlines()
            pids = [int(lines[0].split()[0])] + [int(x) for x in lines[1:] if x.strip().isdigit()]
        except (OSError, ValueError, IndexError):
            return None
        for pid in pids:
            if pid == os.getpid():
                continue
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            except PermissionError:
                pass
            return pid
        return None

    def __enter__(self):
        pid = self.holder()
        if pid:
            raise Busy(pid)
        self.path.write_text(f"{os.getpid()} {now()}\n")
        return self

    def __exit__(self, *exc):
        try:
            if self.path.read_text().split()[0] == str(os.getpid()):
                self.path.unlink()
        except (OSError, IndexError):
            pass


def run(root: Path, model: str, python: str, look_elsewhere: bool = True, quiet_wait: bool = False) -> int:
    try:
        with Lock(root):
            return _run(root, model, python, look_elsewhere, quiet_wait)
    except Busy as b:
        print(f"{root.name} is already being made (process {b.args[0]}); nothing to do until it finishes.")
        return 4


def _run(root: Path, model: str, python: str, look_elsewhere: bool, quiet_wait: bool) -> int:
    r = Run(root)
    r.log(f"=== {root.name}: make everything ===")
    redo = [k for k, v in r.status["steps"].items() if v.get("running")]
    if redo:
        r.log("  picking up where it stopped: " + ", ".join(redo) + " didn't finish last time, so it's redone")
    rec = find_recording(root, r.log, look_elsewhere)
    if rec is None:
        r.log("No recording yet: put the video in Raw (or AirDrop it; it lands in Downloads and gets filed here).")
        r.save("waiting", waiting_for="video")
        return 3
    r.status["recording"] = str(rec)
    r.log(f"  recording: {rec.name}")
    py = [python, "-m"]
    tjson = r.clips / "transcript.json"
    if rec.is_dir() and not (rec / "take.json").exists():     # a Raw folder of cameras + mic
        media = [p for p in rec.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT | AUDIO_EXT]
        rec_marker = max(media, key=lambda p: p.stat().st_mtime) if media else rec
    else:
        rec_marker = rec / "take.json" if rec.is_dir() else rec

    # 2. transcript
    if stale(tjson, rec_marker) or r.interrupted("transcript"):
        if not r.step("transcript", py + ["clipengine", str(rec), "--out", str(r.clips), "--model", model,
                                          "--transcribe-only"]):
            return 1

    # 3. plans
    moments = plan_path(root, "moments")
    if not claude_moments(moments) and os.environ.get("ANTHROPIC_API_KEY"):
        r.log("  no shorts plan from Claude yet: the Claude API picks the moments")
    missing = [k for k in PLANS if not plan_path(root, k).exists()
               or (k == "moments" and not claude_moments(plan_path(root, k)))]
    if missing == ["moments"] and os.environ.get("ANTHROPIC_API_KEY"):
        missing = []                              # the clip engine asks the API itself
    why = ""
    if missing:
        why = write_plans(r, missing, background=not look_elsewhere)
        missing = [k for k in missing if not plan_path(root, k).exists()]
    before = r.status.get("outdated_plans") or {}
    outdated = outdated_plans(root, before)
    if outdated:
        why = ("These plans were written for another transcript of the recording, so their sentence numbers point at "
               "the wrong lines: " + ", ".join(PLANS[k][1] for k in outdated) + ". They need to be written again.")
        r.log("  ✗ " + why)
        if not set(outdated) <= set(before):
            notify("The plans for " + root.name + " are out of date", "They were written for another transcript. Say: "
                   "make the plans for " + root.name)
        missing += list(outdated)
    r.status["outdated_plans"] = outdated
    if missing:
        note = waiting_note(root, missing, why)
        first_time = r.status.get("state") != "waiting" or r.status.get("waiting_for") != "plans"
        r.log("Waiting for Claude's plans: " + ", ".join(PLANS[k][1] for k in missing))
        r.save("waiting", waiting_for="plans", missing=[PLANS[k][1] for k in missing])
        if first_time and not quiet_wait and not why:
            notify("Transcript ready: " + root.name, "Claude can make the plans now. Say: make the plans for " + root.name)
        return 3
    (root / "WAITING FOR CLAUDE.md").unlink(missing_ok=True)
    r.status.pop("missing", None)

    # 4. shorts
    clips_json = r.clips / "clips.json"
    if stale(clips_json, moments, tjson) or r.interrupted("shorts"):
        if claude_moments(moments):
            try:                                  # the plan check: seconds now instead of a weak short later
                from .plancheck import check_episode
                code, text = check_episode(root)
                for ln in text.splitlines():
                    r.log("  " + ln if ln else "")
            except Exception as e:                # never stops a run
                r.log(f"  (plan check skipped: {e})")
        cmd = py + ["clipengine", str(rec), "--out", str(r.clips), "--model", model, "--no-hook"]
        if claude_moments(moments):
            cmd += ["--moments", str(moments)]
        if not r.step("shorts", cmd):
            return 1

    # the episode's own camera file (a take's phone video, or the video itself)
    try:
        video = Path(json.loads(clips_json.read_text())["source"])
    except (OSError, ValueError, KeyError):
        video = rec
    # 5. cold open
    co_plan, co_made = plan_path(root, "coldopen"), r.clips / "hook-cold-open.mp4"
    if stale(co_made, co_plan, tjson) or r.interrupted("cold open"):
        try:                                      # what a top editor would flag in the plan (never stops a run)
            from . import playbook
            for ln in playbook.report(playbook.check_coldopen(json.loads(co_plan.read_text()),
                                                              json.loads(tjson.read_text()))).splitlines():
                r.log("  " + ln)
        except Exception as e:
            r.log(f"  (cold open plan check skipped: {e})")
        if not r.step("cold open", py + ["clipengine.coldopen", str(video), "--clips", str(r.clips), "--plan", str(co_plan)]):
            return 1
    # 6. full episode
    ep_plan = plan_path(root, "episode")
    ep_made = r.clips / "episode.mp4"
    if stale(ep_made, ep_plan, co_made, tjson) or r.interrupted("full episode"):
        if not r.step("full episode", py + ["clipengine.episode", str(video), "--clips", str(r.clips), "--plan",
                                            str(ep_plan), "--model", model, "--mac-dir", str(r.clips)]):
            return 1
    # 7. publish kit (makes the thumbnail when there isn't one)
    pub_plan, pub_made = plan_path(root, "publish"), r.publish / "publish.json"
    if stale(pub_made, pub_plan, ep_made, clips_json) or r.interrupted("publish kit"):
        # exit 2 = the kit is made but has red checks: those are listed for the team, not a crash
        if not r.step("publish kit", py + ["clipengine.publish", str(root)], ok_codes=(0, 2)):
            return 1

    # 8. one ping
    try:
        kit = json.loads(pub_made.read_text())
        bad = [c for c in kit.get("checks", []) if c.get("must") and not c.get("ok")]
    except (OSError, ValueError):
        kit, bad = {}, []
    total = round(sum(s.get("minutes", 0) for s in r.status["steps"].values()), 1)
    already = r.status.get("state") == "ready"
    r.save("ready", step=None, fixes_needed=len(bad), minutes=total)
    if bad:
        r.log(f"Ready, with {len(bad)} thing(s) to fix first (see Publish/APPROVE AND POST.md).")
    r.log(f"✓ Ready to approve: open {APPROVE_APP} > this episode > Approve & post. Nothing has been posted.")
    if not already:
        notify("Ready to approve: " + root.name,
               (f"{len(bad)} thing(s) to fix first. " if bad else "") + f"Open {APPROVE_APP} > Approve & post.")
    # 9. finished videos to the team's drive (or a window asking where); on its own, so the run ends now
    from . import deliver
    if deliver.waiting(root) and not os.environ.get("CLIPENGINE_NO_DELIVER"):
        with open(r.logf, "a") as lg:
            subprocess.Popen([sys.executable, "-m", "clipengine.deliver", str(root), "--ask"], cwd=ENGINE,
                             stdout=lg, stderr=subprocess.STDOUT, start_new_session=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.run", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode_folder")
    ap.add_argument("--model", default=os.environ.get("CLIPENGINE_MODEL", "large-v3-turbo"))
    ap.add_argument("--no-look", action="store_true", help="don't pick up videos from Downloads/Movies")
    a = ap.parse_args(argv)
    root = Path(a.episode_folder).expanduser()
    if not root.is_dir():
        print(f"No such episode folder: {root}", file=sys.stderr)
        return 2
    return run(root, a.model, sys.executable, look_elsewhere=not a.no_look)


if __name__ == "__main__":
    raise SystemExit(main())
