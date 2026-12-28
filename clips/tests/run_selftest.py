"""Self-test for clipengine.run and clipengine.watch (no rendering: the steps are faked).

    python tests/run_selftest.py
Checks: a dropped phone video gets filed into the current episode; the run waits for Claude's plans and
says which; it then runs every step in order, pings once, and re-running does nothing new.
"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

from scratch import scratch  # noqa: E402
home = Path(scratch())
os.environ["HOME"] = str(home)
os.environ["CLIPENGINE_NO_NOTIFY"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import run as R, watch as W   # noqa: E402

pings, steps = [], []
R.notify = lambda t, x: pings.append(t)
R.settled = lambda p, wait=0: True


def fake_step(self, name, cmd, **kw):
    steps.append(name)
    out = {"transcript": self.clips / "transcript.json", "shorts": self.clips / "clips.json",
           "cold open": self.clips / "hook-cold-open.mp4", "full episode": self.clips / "episode.mp4",
           "publish kit": self.publish / "publish.json"}[name]
    out.parent.mkdir(parents=True, exist_ok=True)
    body = {"source": str(self.status["recording"]), "checks": []} if out.suffix == ".json" else {}
    out.write_text(json.dumps(body))
    self.status["steps"][name] = {"ok": True, "minutes": 0.1}
    return True


R.Run.step = fake_step
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


ep = home / "Movies" / "My Show" / "Episode 1 - Test"
(ep / "Raw").mkdir(parents=True)
(home / "Downloads").mkdir()
W.SHOW, W.SUPPORT = home / "Movies" / "My Show", home / "Library/Application Support/Take One"
W.STATE, W.HANDOFF = W.SUPPORT / "watch-state.json", W.SUPPORT / "episode.json"
W.SETTLE = 0                     # the made-up plans here are seconds old
W.SUPPORT.mkdir(parents=True)
W.save_state({"installed": time.time() - 60, "seen": [], "told": []})

vid = home / "Downloads" / "IMG_0001.MOV"
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=64x36:d=65", "-f", "lavfi", "-i",
                "anullsrc", "-t", "65", "-shortest", str(vid)], check=True)

# no episode picked: the video stays, one ping
W.one_pass(log=lambda *_: None)
check("video left in Downloads when no episode is picked", vid.exists())
check("one ping about it", pings == ["Got a new video: IMG_0001.MOV"])
W.one_pass(log=lambda *_: None)
check("no second ping for the same video", len(pings) == 1)

# the host sent Episode 1 to Take One
W.HANDOFF.write_text(json.dumps({"folder": str(ep)}))
pings.clear()
W.one_pass(log=lambda *_: None)
check("video filed into the episode's Raw", (ep / "Raw" / "IMG_0001.MOV").exists() and not vid.exists())
st = json.loads((ep / "run-status.json").read_text())
check("transcript made, then waiting for Claude's plans", steps == ["transcript"] and st["state"] == "waiting"
      and st["waiting_for"] == "plans" and len(st["missing"]) == 4)
check("waiting note written", (ep / "WAITING FOR CLAUDE.md").exists())
check("pinged: filed + transcript ready", [p.split(":")[0] for p in pings] == ["Filed IMG_0001.MOV", "Transcript ready"])
W.one_pass(log=lambda *_: None)
check("no repeat ping while still waiting", len(pings) == 2)

# Claude's plans arrive
(ep / "Clips" / "moments.json").write_text(json.dumps({"clips": [{"start": 1, "end": 20}]}))
for n in ("coldopen.json", "episode.json"):
    (ep / "Clips" / n).write_text("{}")
(ep / "Publish").mkdir(exist_ok=True)
(ep / "Publish" / "publish-plan.json").write_text("{}")
time.sleep(1.1)
W.one_pass(log=lambda *_: None)
st = json.loads((ep / "run-status.json").read_text())
check("every step ran in order", steps == ["transcript", "shorts", "cold open", "full episode", "publish kit"])
check("ready to approve, one ping", st["state"] == "ready" and pings[-1].startswith("Ready to approve") and len(pings) == 3)
check("waiting note removed", not (ep / "WAITING FOR CLAUDE.md").exists())
W.one_pass(log=lambda *_: None)
check("nothing re-runs when nothing changed", len(steps) == 5 and len(pings) == 3)

# Claude changes the episode plan: only the episode and the kit run again
time.sleep(1.1)
(ep / "Clips" / "episode.json").write_text('{"title": "x"}')
time.sleep(2.1)
os.utime(ep / "Clips" / "episode.json")
W.one_pass(log=lambda *_: None)
check("a new episode plan re-makes only the episode and the kit", steps[5:] == ["full episode", "publish kit"])
# day-by-day posting: clips one a day in the host's order
from clipengine.post import when_for  # noqa: E402
ap = {"drip": {"start": "2099-01-05T12:00", "every_hours": 24, "order": [2, 1, 3]}, "schedule": "2099-01-01T09:00"}
check("drip: clip 2 first", when_for("clip2.tiktok", {"clip": 2}, ap) == "2099-01-05T12:00")
check("drip: clip 3 on day three", when_for("clip3.youtube", {"clip": 3}, ap) == "2099-01-07T12:00")
check("drip: the episode keeps its own time", when_for("episode.youtube", {}, ap) == "2099-01-01T09:00")
check("a time already past means now", when_for("clip1.x", {"clip": 1, "at": "2001-01-01T00:00"}, ap) is None)
# a transcript redo cut off half way (sleep, a crash): the next run still moves the plans' ids
_tw = [{"w": w, "s": i * 0.5, "e": i * 0.5 + 0.3} for i, w in enumerate("One two. Three four.".split())]
from clipengine.transcribe import sentences as _s0
(ep / "Clips" / "transcript.json").write_text(json.dumps({"words": _tw, "sentences": _s0(_tw)}))
(ep / "Clips" / "coldopen.json").write_text(json.dumps({"bites": [{"s": 1, "e": 1}]}))
_tw2 = [{"w": "Zero.", "s": 0.0, "e": 0.2}] + [{**w, "s": w["s"] + 0.3, "e": w["e"] + 0.3} for w in _tw]
_fail = {"n": 1}


def _redo(self, name, cmd, **kw):
    if name == "transcript":
        if _fail["n"]:
            _fail["n"] -= 1
            return False                                   # cut off
        (self.clips / "transcript.json").write_text(json.dumps({"words": _tw2, "sentences": _s0(_tw2)}))
        self.status["steps"][name] = {"ok": True, "minutes": 0.1}
        return True
    return fake_step(self, name, cmd, **kw)


R.Run.step = _redo
time.sleep(1.1)
os.utime(ep / "Raw" / "IMG_0001.MOV")
R.run(ep, "small.en", sys.executable, look_elsewhere=False, quiet_wait=True)
check("a cut-off redo leaves a note to remap the plans", (ep / "Clips" / ".remap-pending.json").exists())
R.run(ep, "small.en", sys.executable, look_elsewhere=False, quiet_wait=True)
_bite = json.loads((ep / "Clips" / "coldopen.json").read_text())["bites"][0]
check("after the redo finishes, the plans follow their words", _bite == {"s": 2, "e": 2})
check("and the note is gone", not (ep / "Clips" / ".remap-pending.json").exists())

# cut off LATE: the new transcript was saved, the step never marked done (the computer died). The next run
# must not take the new file for the old one.
(ep / "Clips" / "coldopen.json").write_text(json.dumps({"bites": [{"s": 1, "e": 1}]}))
(ep / "Clips" / "transcript.json").write_text(json.dumps({"words": _tw, "sentences": _s0(_tw)}))
_late = {"n": 1}


class _Died(Exception):
    pass


def _redo_late(self, name, cmd, **kw):
    if name == "transcript":
        self.status["steps"][name] = {"running": True, "at": R.now()}
        self.save("working", step=name)
        (self.clips / "transcript.json").write_text(json.dumps({"words": _tw2, "sentences": _s0(_tw2)}))
        if _late["n"]:
            _late["n"] -= 1
            raise _Died()
        self.status["steps"][name] = {"ok": True, "minutes": 0.1}
        return True
    return fake_step(self, name, cmd, **kw)


R.Run.step = _redo_late
time.sleep(1.1)
os.utime(ep / "Raw" / "IMG_0001.MOV")
try:
    R.run(ep, "small.en", sys.executable, look_elsewhere=False, quiet_wait=True)
except _Died:
    pass
(ep / ".run.lock").unlink(missing_ok=True)
R.run(ep, "small.en", sys.executable, look_elsewhere=False, quiet_wait=True)
_bite = json.loads((ep / "Clips" / "coldopen.json").read_text())["bites"][0]
check("a redo cut off after the new transcript was saved still moves the plans", _bite == {"s": 2, "e": 2})
check("and its note is gone", not (ep / "Clips" / ".remap-pending.json").exists())
R.Run.step = fake_step
print("ALL OK" if ok else "SOME FAILED")
# a redone transcript that splits sentences differently: the plans' sentence ids follow the WORDS
# (studio test 12-28: "My" moved from before a pause to after it, which joined two sentences)
import tempfile as _tf, json as _json
from pathlib import Path as _P
from clipengine import run as _run
from clipengine.transcribe import sentences as _sents


def _tr(spec):
    ws = [{"w": w, "s": s, "e": s + 0.3} for w, s in spec]
    return {"words": ws, "sentences": _sents(ws)}


_old = _tr([("Gone", 0.0), ("in", 0.4), ("a", 0.8), ("flash.", 1.2), ("My", 1.6), ("car", 4.0), ("is", 4.4),
            ("fixed.", 4.8), ("A", 6.0), ("lot", 6.4), ("of", 6.8), ("doubts.", 7.2), ("Yes.", 9.0)])
_new = _tr([("Gone", 0.0), ("in", 0.4), ("a", 0.8), ("flash.", 1.2), ("My", 3.6), ("car", 4.0), ("is", 4.4),
            ("fixed.", 4.8), ("A", 6.0), ("lot", 6.4), ("of", 6.8), ("doubts.", 7.2), ("Yes.", 9.0)])
_txt = lambda tr, i: next(x["text"] for x in tr["sentences"] if x["id"] == i)
_my = next(x["id"] for x in _old["sentences"] if x["text"].startswith("My"))
_doubt = next(x["id"] for x in _old["sentences"] if "doubts" in x["text"])
assert len(_old["sentences"]) != len(_new["sentences"]), "the test needs the split to change"
_root = _P(scratch()) / "Ep"
(_root / "Clips").mkdir(parents=True)
(_root / "Clips" / "moments.json").write_text(_json.dumps({"clips": [{"start_sentence": _my, "end_sentence": _doubt,
                                                                       "start": 6.5}]}))
(_root / "Clips" / "coldopen.json").write_text(_json.dumps({"bites": [{"s": _doubt, "e": _doubt}]}))
(_root / "Clips" / "episode.json").write_text(_json.dumps({"drop_sentences": [_doubt], "chapters": [[1, "Intro"]]}))
_run.remap_plans(_root, _old, _new, log=lambda *a: None)
_m = _json.loads((_root / "Clips" / "moments.json").read_text())["clips"][0]
_b = _json.loads((_root / "Clips" / "coldopen.json").read_text())["bites"][0]
_e = _json.loads((_root / "Clips" / "episode.json").read_text())
assert _txt(_new, _m["start_sentence"]).startswith("My"), _m
assert "doubts" in _txt(_new, _m["end_sentence"]) and _m["start"] == 6.5, _m
assert _b["s"] == _b["e"] and "doubts" in _txt(_new, _b["s"]), _b            # never played twice
assert all("doubts" in _txt(_new, i) for i in _e["drop_sentences"]), _e
assert len(list((_root / "Leftovers").glob("*/*.json"))) == 3, "every plan kept, changed or not"
assert _run.remap_plans(_root, _new, _new, log=lambda *a: None) == 0
# a line moving into sentence 0 (a real id), and back-to-back sentences that share an edge time
_o2 = _tr([("Hi", 0.0), ("there.", 0.3), ("Next", 0.6), ("one.", 0.9)])
_n2 = _tr([("Hi", 0.0), ("there", 0.3), ("next", 0.6), ("one.", 0.9)])
(_root / "Clips" / "coldopen.json").write_text(_json.dumps({"bites": [{"s": 1, "e": 1}]}))
_run.remap_plans(_root, _o2, _n2, log=lambda *a: None)
assert _json.loads((_root / "Clips" / "coldopen.json").read_text())["bites"][0] == {"s": 0, "e": 0}
_o3 = {"words": _o2["words"], "sentences": [{**x} for x in _o2["sentences"]]}
_n3 = {"words": [dict(w) for w in _o2["words"]] + [{"w": "More.", "s": 1.5, "e": 1.8}], "sentences": None}
_n3["sentences"] = [{"id": 0, "s": 0.0, "e": 0.6, "w0": 0, "w1": 1, "text": "Hi there."},
                    {"id": 1, "s": 0.6, "e": 1.2, "w0": 2, "w1": 3, "text": "Next one."},
                    {"id": 2, "s": 1.5, "e": 1.8, "w0": 4, "w1": 4, "text": "More."}]
_o3["sentences"][0]["e"] = 0.6                               # sentence 0 ends where sentence 1 starts
(_root / "Clips" / "coldopen.json").write_text(_json.dumps({"bites": [{"s": 1, "e": 1}]}))
_run.remap_plans(_root, _o3, _n3, log=lambda *a: None)
assert _json.loads((_root / "Clips" / "coldopen.json").read_text())["bites"][0] == {"s": 1, "e": 1}
print("a redone transcript moves the plans' sentence ids with their words, every old plan kept: ok")

# the helper leaves a folder on hold alone, and waits until plans have stopped changing
import os as _os, tempfile as _tf, time as _time  # noqa: E402
with _tf.TemporaryDirectory() as _d:
    _r = Path(_d) / "Ep"
    (_r / "Clips").mkdir(parents=True), (_r / "Raw").mkdir()
    (_r / "run-status.json").write_text('{"state": "ready"}')
    _os.utime(_r / "run-status.json", (_time.time() - 600,) * 2)
    _p = _r / "Clips" / "episode.json"
    _p.write_text("{}")
    assert W.wants_run(_r, {"installed": 0}), "new plans should start a run"
    W.SETTLE = 120
    assert 110 < W.unsettled(_r) <= 120, "a plan saved just now hasn't settled"
    _os.utime(_p, (_time.time() - 130,) * 2)
    assert W.unsettled(_r) == 0 and W.wants_run(_r, {"installed": 0})
    _os.utime(_p, (_time.time() + 9999,) * 2)
    assert W.unsettled(_r) <= 120, "a wrong clock must never hold a run up for long"
    (_r / W.HOLD).write_text("")
    assert not W.wants_run(_r, {"installed": 0}), "a folder on hold was run"
print("the helper waits for plans to settle and leaves a folder on hold alone: ok")

# a short the quality check holds back is said out loud, with why
from clipengine.run import held_back as _hb  # noqa: E402
_l = """    quality check 1: 8/10 (estimate)
    held back: No odd close-ups: too close
    held back: Badge clear: overlaps
  short 3
    held back: Length: too long
"""
assert _hb(_l) == ["No odd close-ups: too close; Badge clear: overlaps", "Length: too long"], _hb(_l)
assert _hb("all good") == []
print("held-back shorts are named: ok")

sys.exit(0 if ok else 1)
