"""Self-test: an episode survives the computer sleeping, crashing or losing power mid-run.

    python tests/resume_selftest.py
Checks: a step left "running" is redone (and only what depends on it); a live run blocks a second one, a dead
one's lock is taken over; the background resumer finds interrupted episodes and leaves waiting ones alone;
failures are explained in plain words with what to do.
"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

from scratch import scratch  # noqa: E402
home = Path(scratch())
os.environ["HOME"] = str(home)
os.environ["CLIPENGINE_NO_NOTIFY"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import run as R, resume  # noqa: E402

ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


steps = []
OUT = {"transcript": ("Clips", "transcript.json"), "shorts": ("Clips", "clips.json"),
       "cold open": ("Clips", "hook-cold-open.mp4"), "full episode": ("Clips", "episode.mp4"),
       "publish kit": ("Publish", "publish.json")}
real_step = R.Run.step


def fake_step(self, name, cmd, **kw):
    steps.append(name)
    out = self.root.joinpath(*OUT[name])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"source": str(self.status["recording"]), "checks": []}))
    self.status["steps"][name] = {"ok": True, "minutes": 0.1}
    return True


R.Run.step = fake_step
R.notify = lambda *a: None

ep = home / "Episodes" / "Episode 1 - Test"
for d in ("Raw", "Clips", "Publish"):
    (ep / d).mkdir(parents=True)
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=64x36:d=25", "-f", "lavfi", "-i",
                "anullsrc", "-t", "25", "-shortest", str(ep / "Raw" / "CamA.mov")], check=True)
(ep / "Clips" / "moments.json").write_text(json.dumps({"clips": [{"start_sentence": 1, "end_sentence": 2}]}))
for n in ("coldopen.json", "episode.json"):
    (ep / "Clips" / n).write_text("{}")
(ep / "Publish" / "publish-plan.json").write_text("{}")
time.sleep(1.1)
check("a clean run makes every step", R.run(ep, "x", sys.executable, look_elsewhere=False) == 0 and len(steps) == 5)

# the Mac went to sleep / lost power in the middle of the full episode: its file is half-made but newer than
# everything, and the status still says "running"
st = json.loads((ep / "run-status.json").read_text())
st["state"], st["step"] = "working", "full episode"
st["steps"]["full episode"] = {"running": True}
(ep / "run-status.json").write_text(json.dumps(st))
(ep / "Clips" / "episode.mp4").write_text("half")
check("the resumer finds the interrupted episode", resume.interrupted(home / "Episodes") == [ep])
steps.clear()
check("the next run finishes it", R.run(ep, "x", sys.executable, look_elsewhere=False) == 0)
check("only the interrupted step (and what needs it) is redone", steps == ["full episode", "publish kit"])
check("its log says it picked up where it stopped", "picking up where it stopped" in (ep / "run.log").read_text())
check("a finished episode isn't picked up again", resume.interrupted(home / "Episodes") == [])

# one run at a time
lock = ep / ".run.lock"
lock.write_text(f"{os.getppid()} now\n")              # a live process
check("a second run while one is alive does nothing (exit 4)", R.run(ep, "x", sys.executable, look_elsewhere=False) == 4)
lock.write_text(f"999999 then\n{os.getppid()}\n")    # the run died but the step it started is still going
check("a step still running after its run died also blocks a second run", R.run(ep, "x", sys.executable, look_elsewhere=False) == 4)
lock.write_text("999999 then\n999998\n")            # a crashed run's lock, its step gone too
steps.clear()
check("a crashed run's lock is taken over", R.run(ep, "x", sys.executable, look_elsewhere=False) == 0)
check("the lock is removed after the run", not lock.exists())

# a person is needed: never resumed automatically
st = json.loads((ep / "run-status.json").read_text())
st.update(state="waiting", waiting_for="plans")
(ep / "run-status.json").write_text(json.dumps(st))
check("an episode waiting for Claude's plans is left alone", resume.interrupted(home / "Episodes") == [])
st.update(state="working", resumes=3)
(ep / "run-status.json").write_text(json.dumps(st))
check("after 3 automatic tries it stops trying", resume.interrupted(home / "Episodes") == [])

# failures in plain words
R.Run.step = real_step
r = R.Run(ep)
r.status["recording"] = "x"
cases = [("No space left on device", 1, "disk"), ("Traceback (most recent call last):\n  KeyError: 'x'", 1, "internal"),
         ("[mov] moov atom not found", 1, "video"), ("", -15, "stopped"), ("hmm", 1, "unknown"),
         ("Traceback (most recent call last):\nFileNotFoundError: [Errno 2] No such file or directory: 'Raw/a.mov'", 1, "input")]
for text, code, kind in cases:
    got = R.explain(text, code)
    check(f"explains {kind!r}", got[0] == kind and got[1] and got[2])
fail = r.step("cold open", [sys.executable, "-c", "import sys; print('ENOSPC: No space left on device'); sys.exit(1)"])
st = json.loads((ep / "run-status.json").read_text())
check("a failed step says what happened and what to do", not fail and st["state"] == "failed"
      and st["error_kind"] == "disk" and "Free up space" in st["error_fix"])
check("and its run.log says it too", "What to do: Free up space" in (ep / "run.log").read_text())
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
