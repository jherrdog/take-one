"""Self-test for clipengine.plans: Claude's automatic plans (a stand-in `claude` command, nothing is called).

    python tests/plans_selftest.py
Checks: good plans are written and the run carries on by itself; a plan somebody made is never touched; a bad plan
gets one correction and is never saved if it's still wrong; a failure is told once, in plain words, and not
retried in a loop; it stays off for studios that didn't turn it on and inside Claude Code.
"""
import json, os, stat, sys, tempfile, time
from pathlib import Path

home = Path(tempfile.mkdtemp())
os.environ.update(HOME=str(home), CLIPENGINE_NO_NOTIFY="1", CLIPENGINE_NO_DELIVER="1")
os.environ.pop("CLAUDECODE", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import plans as P, run as R   # noqa: E402

exe, answers, calls = home / "bin" / "claude", home / "answers.json", home / "calls.jsonl"
exe.parent.mkdir()
exe.write_text(f"""#!{sys.executable}
import json, os, sys
a = json.load(open({str(answers)!r}))
with open({str(calls)!r}, "a") as f:
    f.write(json.dumps({{"args": sys.argv[1:], "in": sys.stdin.read(), "key": "ANTHROPIC_API_KEY" in os.environ}}) + "\\n")
out = a.pop(0) if len(a) > 1 else a[0]
json.dump(a, open({str(answers)!r}, "w"))
print(json.dumps(out)); sys.exit(1 if out.get("is_error") else 0)
""")
exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
os.environ["PATH"] = f"{exe.parent}{os.pathsep}{os.environ['PATH']}"
os.environ["ANTHROPIC_API_KEY"] = "not-a-key"
P.STUDIO.auto_plans, P.STUDIO.banned_words = True, ["zebra"]

text = ["I almost quit the show.", "Nobody was watching at all.", "Then one letter changed my mind.", "So I stayed."]
words, sents, t = [], [], 0.0
for i, line in enumerate(text):
    w0, s0 = len(words), t
    for w in line.split():
        words.append({"w": w, "s": round(t, 2), "e": round(t + 0.6, 2), "p": 0.9})
        t += 0.65
    sents.append({"id": i, "s": s0, "e": words[-1]["e"], "w0": w0, "w1": len(words) - 1, "text": line})
    t += 1.0
ASK = {"stranger": "Yes.", "stop": "I almost quit the show.", "repeat": "one letter changed my mind", "music": "Yes.", "send": "Yes."}
CLIP = {"story": [[0, 3]], "title": "I almost quit", "caption": "One letter.", "context": "Year one of the show, no audience",
        "turn": [2], "key": 2, "mood": "tender", "ask": ASK}
GOOD = {"moments": {"clips": [CLIP]},
        "coldopen": {"title_lines": ["I almost", "quit"], "bites": [{"s": 2, "section": "A", "frame": "tight"}]},
        "episode": {"title": "I Almost Quit", "drop_sentences": [], "chapters": [[0, "Quitting"]]},
        "publish": {"title": "I Almost Quit", "description": "One letter.", "show_notes": "One letter."}}
BAD = {**GOOD, "episode": {"title": "x", "chapters": [[99, "Nowhere"]]}}
pings, steps, ok = [], [], True
R.notify = lambda a, b: pings.append((a, b))


def step(self, name, cmd, **kw):
    steps.append(name)
    out = {"transcript": self.clips / "transcript.json", "shorts": self.clips / "clips.json",
           "cold open": self.clips / "hook-cold-open.mp4", "full episode": self.clips / "episode.mp4",
           "publish kit": self.publish / "publish.json"}[name]
    out.parent.mkdir(parents=True, exist_ok=True)
    if name == "transcript":
        out.write_text(json.dumps({"duration": t, "words": words, "sentences": sents}))
        out.with_suffix(".txt").write_text("\n".join(f"S{s['id']:04d} {s['text']}" for s in sents))
        time.sleep(0.02)
    else:
        out.write_text(json.dumps({"source": "x.mov", "checks": []}))
    return True


R.Run.step = step
R.find_recording = lambda root, *a: root / "Raw" / "CamA.mov"


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


def episode(name, *replies, background=True, before=None):
    ep = home / "eps" / name
    (ep / "Raw").mkdir(parents=True, exist_ok=True)
    if not (ep / "Raw" / "CamA.mov").exists():
        (ep / "Raw" / "CamA.mov").write_bytes(b"0")
    if before:
        before(ep)
    answers.write_text(json.dumps(replies)); calls.write_text(""); pings.clear(); steps.clear()
    code = R.run(ep, "m", sys.executable, look_elsewhere=not background)
    return ep, code, [json.loads(x) for x in calls.read_text().splitlines()]


def says(plans):
    return {"result": "", "structured_output": plans}


ep, code, asked = episode("Good", says(GOOD))
check("the run went from transcript to ready by itself", code == 0 and steps == [
    "transcript", "shorts", "cold open", "full episode", "publish kit"])
check("all four plans written", all(R.plan_path(ep, k).exists() for k in R.PLANS))
check("Claude was asked once, with no tools and no API key", len(asked) == 1 and not asked[0]["key"]
      and asked[0]["args"][asked[0]["args"].index("--tools") + 1] == "")
check("the transcript went in as material", "<transcript>\nS0000 I almost quit" in asked[0]["in"])


weak = {**CLIP, "title": "Weak", "context": ""}
two = {**GOOD, "moments": {"clips": [weak, CLIP]},
       "publish": {**GOOD["publish"], "clips": {"1": {"caption": "weak"}, "2": {"caption": "kept"}}, "drip_order": [2, 1]}}
ep, code, asked = episode("One weak short", says(two))
kept, words_ = (json.loads(R.plan_path(ep, k).read_text()) for k in ("moments", "publish"))
check("a short that can't stand alone goes back twice, then is left out", code == 0 and len(asked) == 3
      and "no \"context\" line" in asked[1]["in"] and [c["title"] for c in kept["clips"]] == ["I almost quit"])
check("and the posts still belong to the right shorts", words_["clips"] == {"1": {"caption": "kept"}}
      and words_["drip_order"] == [1])


P.taste_brief = lambda: "- Start on the surprise."
check("what the host taught us reaches whoever plans the shorts, and only them", "Start on the surprise" in
      P.brief(["moments", "episode"]) and "Start on the surprise" not in P.brief(["episode"]))
P.taste_brief = lambda: ""


def by_hand(ep):
    (ep / "Clips").mkdir()
    (ep / "Clips" / "episode.json").write_text('{"title": "Mine"}')


ep, code, asked = episode("Partly by hand", says({k: v for k, v in GOOD.items() if k != "episode"}), before=by_hand)
check("a plan somebody made is left alone", json.loads((ep / "Clips/episode.json").read_text()) == {"title": "Mine"}
      and code == 0)

ep, code, asked = episode("Fixed", says(BAD), says(GOOD))
check("a wrong plan gets one correction", len(asked) == 2 and "no sentence 99" in asked[1]["in"] and code == 0)

ep, code, asked = episode("Still wrong", says(BAD))
note = (ep / "WAITING FOR CLAUDE.md").read_text()
check("still wrong: nothing saved, the run waits", code == 3 and not any(R.plan_path(ep, k).exists() for k in R.PLANS))
check("and says why, once", len(pings) == 1 and "no sentence 99" in pings[0][1] and "no sentence 99" in note)

ep, code, asked = episode("Banned", says({**GOOD, "publish": {**GOOD["publish"], "title": "Zebras"}}))
check("a banned word is never saved", code == 3 and "never allows" in pings[0][1])

out = {"is_error": True, "result": "Not logged in · Please run /login"}
ep, code, asked = episode("Signed out", out)
check("signed out: says so in plain words", code == 3 and "signed out" in pings[0][1] and "claude auth login" in pings[0][1])
_, code, asked = episode("Signed out", out)
check("the next background pass doesn't ask again right away", code == 3 and not asked and not pings)
check("and the note still says why", "signed out" in (ep / "WAITING FOR CLAUDE.md").read_text())
st = json.loads((ep / "run-status.json").read_text())
st["auto_plans"].update(at=0, tries=P.MAX_TRIES)
(ep / "run-status.json").write_text(json.dumps(st))
_, code, asked = episode("Signed out", says(GOOD))
check("it stops after 3 background tries", code == 3 and not asked)
_, code, asked = episode("Signed out", says(GOOD), background=False)
check("Make everything asks again", code == 0 and len(asked) == 1)

def torn(root, *a):
    raise FileNotFoundError("transcript.txt")


real, P.write = P.write, torn
ep, code, asked = episode("Unexpected", says(GOOD))
check("anything unexpected is told too, and the helper keeps going", code == 3 and "transcript.txt" in pings[0][1])
P.write = real

ep, code, asked = episode("Good", says(GOOD))
check("an episode that's done stays done", code == 0 and not asked and not steps)
tj = ep / "Clips" / "transcript.json"
again = json.loads(tj.read_text())
again["sentences"] = again["sentences"][1:]
tj.rename(tj.with_name("transcript-before.json"))
time.sleep(0.02)
tj.write_text(json.dumps(again))
ep, code, asked = episode("Good", says(GOOD))
check("transcribed again: old plans aren't used on new sentence numbers, and it says so once", code == 3
      and not steps and not asked and len(pings) == 1 and "another transcript" in (ep / "WAITING FOR CLAUDE.md").read_text())
_, code, _ = episode("Good", says(GOOD))
check("and doesn't repeat itself", code == 3 and not pings)
tj.with_name("transcript-before.json").unlink()
again["sentences"] = [{**x, "id": i} for i, x in enumerate(again["sentences"])] + [{**again["sentences"][-1], "id": 3}]
tj.write_text(json.dumps(again))
_, code, _ = episode("Good", says(GOOD))
check("the same numbers on different lines are caught too", code == 3 and "shorts" not in steps)


def copied(ep):
    (ep / "Clips").mkdir()
    (ep / "Clips" / "episode.json").write_text('{"title": "Copied", "chapters": [[0, "Start"], [99, "Later"]]}')


ep, code, _ = episode("Copied plan", says({k: v for k, v in GOOD.items() if k != "episode"}), before=copied)
check("a plan naming a sentence that isn't there stops with a reason, not a crash", code == 3 and "shorts" not in steps
      and "episode.json" in (ep / "WAITING FOR CLAUDE.md").read_text())



def old_set(ep):
    copied(ep)
    for key in ("moments", "coldopen"):
        R.plan_path(ep, key).write_text(json.dumps({**GOOD[key], "picked_by": "claude"}))


rest = says({"publish": GOOD["publish"]})
ep, code, _ = episode("Old set", rest, before=old_set)
note = (ep / "WAITING FOR CLAUDE.md").read_text()
check("one plan from another transcript: the others that came with it aren't trusted either", code == 3
      and all(n in note for n in ("moments.json", "coldopen.json", "episode.json")))
time.sleep(0.02)
(ep / "Clips" / "episode.json").write_text(json.dumps(GOOD["episode"]))
_, code, _ = episode("Old set", rest)
note = (ep / "WAITING FOR CLAUDE.md").read_text()
check("writing one again doesn't let the others through", code == 3 and "shorts" not in steps and not pings
      and "moments.json" in note and "`Clips/episode.json`" not in note)
time.sleep(0.02)
for key in ("moments", "coldopen"):
    R.plan_path(ep, key).write_text(json.dumps({**GOOD[key], "picked_by": "claude"}))
_, code, _ = episode("Old set", rest)
check("with all of them written again it carries on", code == 0 and steps == ["shorts", "cold open", "full episode",
                                                                              "publish kit"])

os.environ["CLAUDECODE"] = "1"
_, code, asked = episode("Inside Claude Code", says(GOOD))
check("inside Claude Code it waits for that Claude", code == 3 and not asked)
del os.environ["CLAUDECODE"]
P.STUDIO.auto_plans = False
_, code, asked = episode("Off", says(GOOD))
check("off for a studio that didn't turn it on", code == 3 and not asked)
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
