"""Checks for the editing playbook (clipengine.playbook): YouTube chapter rules, episode checks, shot variety."""
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import episode, playbook, plancheck  # noqa: E402

# every rule has a label and a source
for rid, r in playbook.RULES.items():
    assert r["label"] in "ABC" and r["source"] and r["rule"], rid

# chapters: 0:00 first, 10 s apart (the later name wins), fewer than 3 noted
ch, notes = playbook.fix_chapters([(0, "Cold open"), (62.4, "Intro"), (66, "Why I build"), (300, "Pitch")])
assert ch == [(0.0, "Cold open"), (62.0, "Why I build"), (300.0, "Pitch")], ch
assert len(notes) == 1
ch, notes = playbook.fix_chapters([(3, "A"), (40, "B")])
assert ch[0][0] == 0 and any("YouTube needs 3" in n for n in notes)
print("chapters: ok")

# episode check flags a long cold open, late talk, even shots, a long hold, a missing promise
m = {"hook_length": 150, "offset": 155, "chapters": ["a", "b"], "shot_lengths": [8.5] * 12,
     "angle_holds": [45], "two_cameras": True}
res = {rid: lvl for lvl, rid, _ in playbook.check_episode(m, "Humanity and AI", "we build apps")}
assert all(res[r] == "warn" for r in ("LF-COLDOPEN-LEN", "LF-TALK-BY-2MIN", "LF-CHAPTERS", "LF-PACE-VARY",
                                      "LF-MAX-HOLD", "LF-PROMISE")), res
m = {"hook_length": 60, "offset": 63, "chapters": ["a", "b", "c"], "shot_lengths": [3, 9, 6, 11, 4, 8, 7, 10],
     "angle_holds": [20], "two_cameras": True}
assert all(lvl == "ok" for lvl, _, _ in playbook.check_episode(m, "Humanity and AI", "what about our humanity"))
# chapter density on a 40 min episode: 3 chapters is too sparse, a long title is flagged
m = {"length": 2400, "chapters": ["0:00 Cold open", "1:10 Why a pastor builds apps with AI every single day", "20:00 End"]}
res = [(lvl, rid) for lvl, rid, _ in playbook.check_episode(m)]
assert res.count(("warn", "LF-CHAPTER-DENSITY")) == 2, res
m = {"length": 2400, "chapters": [f"{i * 6}:00 Topic {i}" for i in range(7)]}
assert ("ok", "LF-CHAPTER-DENSITY") in [(l, r) for l, r, _ in playbook.check_episode(m)]
print("episode check: ok")

# shots never sit on one framing for the rest of a long piece when one stretch has no pause
r = random.Random(3)
words, t = [], 0.0
for i in range(1500):
    d = r.uniform(0.15, 0.45)
    words.append({"w": "x," if r.random() < 0.12 else "x", "s": t, "e": t + d})
    t += d + (r.uniform(0.2, 0.5) if r.random() < 0.1 else 0.03)
lens = [s["e"] - s["s"] for s in episode.plan_shots([{"s": 0, "e": t}], words, [])]
assert max(lens) < 40, max(lens)
assert statistics.pstdev(lens) > 0.5, "shot lengths should vary"
print(f"shots: ok ({len(lens)}, longest {max(lens):.1f} s)")

# batch variety in the shorts plan
same = [{"hook": "I built " + x, "title": x, "start": 0, "end": 30} for x in "abcd"]
assert len(plancheck.check_batch(same)) == 2
assert not plancheck.check_batch([{"hook": "Why", "start": 0, "end": 20}, {"hook": "My", "start": 0, "end": 40},
                                  {"hook": "A", "start": 0, "end": 33}])
print("batch: ok")
print("playbook selftest ok")

# one thought (the host, 2026-12-18): out-of-order or skipping pieces, a headline box, a mid-sentence end
ws = []
t = 0.0
for i, w in enumerate("This is the first thought. Here is a second one that lands. And a third line here.".split()):
    ws.append({"w": w, "s": round(t, 2), "e": round(t + 0.6, 2)})
    t += 0.7 + (0.8 if w.endswith(".") else 0)
ends = [w["e"] for w in ws if w["w"].endswith(".")]
starts = [ws[0]["s"]] + [ws[i + 1]["s"] for i, w in enumerate(ws[:-1]) if w["w"].endswith(".")]
sents = [{"id": i, "s": a, "e": b} for i, (a, b) in enumerate(zip(starts, ends))]
E1, S2, E2, S3, E3 = ends[0], starts[1], ends[1], starts[2], ends[2]
msgs = lambda c: " ".join(m for lvl, m in plancheck.check_clip(c, ws, sents) if lvl == "fix")  # noqa: E731
assert "out of recording order" in msgs({"start": S2, "end": E3, "pieces": [[S3, E3], [0.0, E1]]})
assert "skips a stretch" in msgs({"start": 0.0, "end": E3, "pieces": [[0.0, E1], [S3, E3]]})
assert "hook_box" in msgs({"start": 0.0, "end": E2, "hook_box": True})
assert "mid-sentence" in msgs({"start": 0.0, "end": S2 + 1.2})
print("one thought: ok")

# it stands alone (the host, 2026-12-23), and the five questions are answered
from clipengine import moments  # noqa: E402
n = 0
for x in sents:
    x["w0"] = n
    n = next(i for i, w in enumerate(ws) if i >= n and w["w"].endswith(".")) + 1
    x["w1"] = n - 1
ask = {"stranger": "Yes, it names the thing.", "stop": "the first thought", "repeat": "a third line here",
       "music": "Yes, it opens up on the last line.", "send": "Yes."}
story = {"story": [{"s": 0, "from": "the first"}, {"s": 2, "from": "a third"}], "context": "Testing a story",
         "turn": [2], "key": 2, "ask": ask}
plan = lambda **k: moments.normalize({"clips": [{**story, **k}]}, {"words": ws, "sentences": sents})["clips"][0]  # noqa: E731
good = plan()
assert good["text"] == "the first thought. a third line here." and len(good["pieces"]) == 2, good
assert good["turn_at"] == [S3] and good["key_at"] == [S3, E3], good
assert not msgs(good), msgs(good)
assert "\"context\" line" in msgs(plan(context=""))
assert "too long" in msgs(plan(context="one two three four five six seven eight nine ten eleven"))
assert "doesn't know who" in msgs(plan(story=[{"s": 0}], context="")), "\"This is the...\" needs its subject"
assert "out of recording order" in msgs(plan(story=[2, 0]))
assert "answer" in msgs(plan(ask={}))
assert "isn't how it opens" in msgs(plan(ask={**ask, "stop": "a second one"}))
assert "isn't said" in msgs(plan(ask={**ask, "repeat": "something never said"}))
try:
    plan(story=[{"s": 0, "from": "not in there"}])
    raise SystemExit("a line that was never said must be refused")
except ValueError:
    pass
print("stands alone + five questions: ok")

# shorts captions stay clear of the apps' like/comment column (SH-SAFE-ZONES)
from clipengine import shorts  # noqa: E402
assert 1080 / 2 + shorts.CAP_MAX_PX / 2 <= 1080 - playbook.rule("SH-SAFE-ZONES")["right"]
ass = shorts.caption_ass([{"w": w, "s": i * 0.3, "e": i * 0.3 + 0.25} for i, w in
                          enumerate("someone just paid me seven thousand".split())], 3.0)
assert "\\N" in ass, "a page wider than the safe width goes on two lines"
print("safe zones: ok")

# cold-open plan check (before rendering)
words, sents, t = [], [], 0.0
for k in range(12):
    w0 = len(words)
    for j in range(10):
        end = "?" if (k == 11 and j == 9) else ("." if j == 9 else "")
        words.append({"w": f"word{j}{end}", "s": t, "e": t + 0.3})
        t += 0.35
    sents.append({"id": k, "s": words[w0]["s"], "e": words[-1]["e"], "w0": w0, "w1": len(words) - 1})
    t += 1.0
tr = {"words": words, "sentences": sents}
good = {"bites": [{"s": k} for k in (2, 5, 7, 9, 11)]}
res = {(lvl, rid) for lvl, rid, _ in playbook.check_coldopen(good, tr)}
assert ("ok", "LF-COLDOPEN-SHAPE") in res and ("warn", "LF-COLDOPEN-SHAPE") not in res, res
bad = {"bites": [{"s": 0, "e": 3}, {"s": 4}]}            # long first bite, 2 bites, ends on a full stop, short
msgs = [m for lvl, rid, m in playbook.check_coldopen(bad, tr) if lvl == "warn"]
assert len(msgs) == 4, msgs
print("cold open plan: ok")

# shorts opener (SH-OPENER)
assert playbook.opener_note("Let me tell you about the time I".split())[0] == "warn"
assert playbook.opener_note("So I get this question all the time".split())[0] == "warn"
assert playbook.opener_note("Someone just paid me $7,500 to build".split())[0] == "ok"
assert playbook.opener_note("AI is changing how we pray".split()) is None
print("opener: ok")

# music under the talk (LF-MUSIC-UNDER-TALK)
import numpy as np  # noqa: E402
sr = 48000
tt = np.arange(sr * 4) / sr
voice = 0.3 * np.sin(2 * np.pi * 200 * tt) * (np.sin(2 * np.pi * 0.5 * tt) > 0)
music = 0.3 * 10 ** (-12 / 20) * np.sin(2 * np.pi * 330 * tt)
env = np.abs(voice)
from clipengine.media import movavg  # noqa: E402
stm = playbook.speech_to_music_db(voice, music, movavg(env, int(0.2 * sr)))
assert 10 < stm < 14, stm
assert ("warn", "LF-MUSIC-UNDER-TALK") in [(l, r) for l, r, _ in playbook.check_episode({"speech_to_music_db": 6})]
print("music under talk: ok")

# caption line breaks (SH-LINE-BREAKS): never "the | app", break before a preposition
ws = "I built the app in a week".split()
k = shorts._balance(ws)
assert ws[k - 1].lower() not in ("the", "a", "my"), (ws[:k], ws[k:])
ws = "talk to the people".split()
assert shorts._balance(ws) == 1, shorts._balance(ws)
print("line breaks: ok")

# TV-safe: every episode graphic, measured as libass draws it, sits inside the 5% graphics-safe margin
plan = {"title": "T", "host": "Host Name", "host_role": "HOST",
        "pitch": {"app": "A Very Long App Name For Testing The Edges", "from": "Sarah, Dayton OH", "verdict": "BUILD IT"}}
chs = [(0, "Open"), (100, "Why we build apps with AI every single day of the week, all year long"),
       (200, "Pitch an App"), (300, "End")]
boxes = episode.graphics_boxes(episode.graphics_ass(plan, [], chs, [], 400, verdict_at=210))
assert len(boxes) >= 8, boxes          # neutral studio: no pitch segment
res = playbook.check_safe_area(boxes, episode.W, episode.H)
assert res[0][0] == "ok", res
assert playbook.check_safe_area([{"style": "X", "text": "x", "box": [40, 60, 300, 120]}], 1920, 1080)[0][0] == "warn"
print("tv safe: ok")

# caption size: the shorts captions file is read back at its real size, inside BBC's vertical floor
from clipengine import quality, shorts  # noqa: E402
words = [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.35} for i, w in enumerate("this is how we build it".split())]
sizes = quality.style_sizes(shorts.caption_ass(words, 4.0))
lo, hi = playbook.rule("SH-CAPTION-SIZE")
assert sizes["Cap"] >= lo * shorts.H, sizes
assert episode._label("WHY WE BUILD APPS WITH AI EVERY SINGLE DAY") == "WHY WE BUILD APPS WITH AI EVERY SINGLE..."
print("caption size: ok")
