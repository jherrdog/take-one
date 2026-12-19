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
