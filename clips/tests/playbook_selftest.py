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

# a long episode keeps the person: cutting a lot of the talk, or joining two halves of different sentences, is flagged
_talk = [{"id": i, "s": i * 10.0, "e": i * 10.0 + 8, "text": t} for i, t in enumerate(
    ["I built a tool.", "Let me move this lamp.", "just to be honest with you, it was hard.", "It took a year.",
     "I asked for help.", "Then it worked.", "I still use it.", "That is the story."])]
assert plancheck.check_long({"drop_sentences": []}, _talk) == []
assert plancheck.check_long({"drop_sentences": [7]}, _talk) == [], "an ending may be trimmed"
assert plancheck.joined_halves({"drop_sentences": [4, 5, 7]}, _talk) == [], "whole sentences may meet at a cut"
_bad = plancheck.joined_halves({"drop_sentences": [1]}, _talk)
assert len(_bad) == 1 and "a tool. just to be honest" in _bad[0], _bad
assert plancheck.joined_halves({"drop_sentences": [1], "joins_ok": [0]}, _talk) == [], "the plan can say it's meant"
_half = [{**_talk[0], "text": "I built a"}, *_talk[1:3], *_talk[3:]]
def _three(*parts):
    """Lines of one long sentence, as a transcript with words and as sentences; the middle one is left out."""
    ws, ss = [], []
    for n, x in enumerate(parts):
        ss.append({"id": n, "text": x, "w0": len(ws), "w1": len(ws) + len(x.split()) - 1})
        ws += [{"w": y, "s": 0.0, "e": 0.0} for y in x.split()]
    return plancheck.joined_halves({"drop_sentences": [1]}, ss, ws)
for _mid, _n in (("And it's like,", 0), ("yeah,", 0), ("but not", 1), ("you know better,", 1), ("no,", 1)):
    assert len(_three("The kind of person is,", _mid, "it's me, totally.")) == _n, (_mid, "a throwaway may go, a word that turns the line may not")
assert len(plancheck.joined_halves({"drop_sentences": [1, 2]}, _half)) == 1, "a line that breaks off before a cut"
# past half the words, each line left out needs a reason
_most = {"drop_sentences": [2, 3, 4, 5, 6]}
assert len(plancheck.unreasoned(_most, _talk)) == 1 and "2, 3, 4, 5, 6" in plancheck.unreasoned(_most, _talk)[0]
assert "4" in plancheck.unreasoned({**_most, "cut_reasons": {"2-3": "a repeat", "4": " ", "5-6": "off camera"}}, _talk)[0]
assert plancheck.unreasoned({**_most, "cut_reasons": {"2-6": "directions to the editor"}}, _talk) == []
assert plancheck.unreasoned({"drop_sentences": [1]}, _talk) == [], "a normal trim needs none"
# word by word, for shorts and the cold open too: words taken out of the middle of a sentence are refused
def _said(text):
    ws = [{"w": w, "s": i * 0.5, "e": i * 0.5 + 0.4} for i, w in enumerate(text.split())]
    ss, a = [], 0
    for i, w in enumerate(ws):
        if w["w"][-1] in ".?!," or i == len(ws) - 1:
            ss.append({"id": len(ss), "s": ws[a]["s"], "e": w["e"], "w0": a, "w1": i, "text": " ".join(x["w"] for x in ws[a:i + 1])})
            a = i + 1
    return ws, ss
def _cut(text, first, last, **more):           # words first..last of the talk are left out
    ws, ss = _said(text)
    return plancheck.short_halves({"start": 0, "end": 99, "drop_sentences": [[ws[first]["s"], ws[last]["e"]]], **more}, ws, ss)
_kind = "I hoped he would bring goodness carefully, slowly, to other people. That is all."
assert len(_cut(_kind, 6, 7)) == 1 and "goodness to other people" in _cut(_kind, 6, 7)[0]
assert _cut(_kind, 6, 7, joins_ok=[0]) == [], "the plan can say it's meant"
assert _cut("We left. He told me I quit. Then he ran.", 2, 4), "half a line never becomes a new one"
assert _cut("We left. So, um, he ran home.", 2, 3) == [], "a warm-up may go"
assert _cut("We were um going home.", 2, 2) == [] and _cut("We were we were going home.", 0, 1) == [], "so may an um or a restart"
assert _cut("One is done. Two is not. Three is.", 3, 5) == [], "whole sentences may meet"
from clipengine import quality as _q  # noqa: E402
_w, _s5 = _said(_kind)
_no = _q.refused({"start": 0, "end": 99, "title": "T", "drop_sentences": [1]}, _w, _s5, "clip-01-t", log=lambda *a: None)
assert _no["held_back"] and _no["not_made"] and "Not made" in _q.readme_section("clip-01-t", _no)
assert _q.refused({"start": 0, "end": 99, "title": "T"}, _w, _s5, "clip-01-t") is None
from clipengine.coldopen import resolve_bites as _rb  # noqa: E402
_w, _s5 = _said("I built it because of one man, who asked. It was hard for me. And then it worked.")
_o = lambda *b: plancheck.opening_halves({}, _rb(list(b), {"words": _w, "sentences": _s5}), {"words": _w, "sentences": _s5})
assert _o({"s": 0}, {"s": 3}) == [], "a teaser's lines are separate shots"
assert len(_o({"s": 0, "to": "because of"}, {"s": 2, "from": "for me"})) == 1, "two broken halves are not"
print("words are never taken out of the middle of a sentence, in shorts and the cold open: ok")
# and the episode really isn't made
import json as _j, subprocess as _sp, tempfile as _tf  # noqa: E401
with _tf.TemporaryDirectory() as _d:
    _d = Path(_d)
    _sp.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=320x180:d=80:r=30", "-f", "lavfi", "-i",
             "sine=f=200:d=80", "-shortest", "-preset", "ultrafast", str(_d / "v.mp4")], check=True)
    _ws = [{"w": w, "s": s["s"] + i * 0.5, "e": s["s"] + i * 0.5 + 0.4} for s in _talk for i, w in enumerate(s["text"].split())]
    _n, _ss = 0, []
    for s in _talk:
        _k = len(s["text"].split())
        _ss.append({**s, "w0": _n, "w1": _n + _k - 1})
        _n += _k
    (_d / "transcript.json").write_text(_j.dumps({"duration": 80.0, "words": _ws, "sentences": _ss}))
    (_d / "p.json").write_text(_j.dumps({"title": "T", "drop_sentences": [1], "chapters": [[0, "A"]]}))
    _go = lambda *_x: _sp.run([sys.executable, "-m", "clipengine.episode", str(_d / "v.mp4"), "--clips", str(_d), "--plan", str(_d / "p.json"), *_x],
                 capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1])
    assert "cold open isn't in" in _go().stderr, "a missing cold open is found before the long render"
    _r = _go("--no-open")
    assert _r.returncode != 0 and "Episode not made" in _r.stderr and "nobody said" in _r.stderr, _r.stderr[-600:]
    assert not (_d / "episode.mp4").exists()
print("a cut that makes a sentence nobody said stops the episode: ok")
assert any("leaves out 38%" in m for m in plancheck.check_long({"drop_sentences": [4, 5, 6]}, _talk))
assert not plancheck.check_batch([{"hook": "Why", "start": 0, "end": 20}, {"hook": "My", "start": 0, "end": 40},
                                  {"hook": "A", "start": 0, "end": 33}])
print("batch: ok")
print("playbook selftest ok")

# one thought (the host, 2026-12-18): out-of-order or skipping pieces, a headline box, a mid-sentence end
ws = []
t = 0.0
for i, w in enumerate("This is the first thought. Here is a second one that lands. And a third line here.".split()):
    ws.append({"w": w, "s": round(t, 2), "e": round(t + 0.4, 2)})
    t += 0.5 + (0.8 if w.endswith(".") else 0)
ends = [w["e"] for w in ws if w["w"].endswith(".")]
starts = [ws[0]["s"]] + [ws[i + 1]["s"] for i, w in enumerate(ws[:-1]) if w["w"].endswith(".")]
sents = [{"id": i, "s": a, "e": b} for i, (a, b) in enumerate(zip(starts, ends))]
E1, S2, E2, S3, E3 = ends[0], starts[1], ends[1], starts[2], ends[2]
msgs = lambda c: " ".join(m for lvl, m in plancheck.check_clip(c, ws, sents) if lvl == "fix")  # noqa: E731
assert "out of recording order" in msgs({"start": S2, "end": E3, "pieces": [[S3, E3], [0.0, E1]]})
assert "skips a stretch" in msgs({"start": 0.0, "end": E3, "pieces": [[0.0, E1], [S3, E3]]})
assert "hook_box" in msgs({"start": 0.0, "end": E2, "hook_box": True})
assert "mid-sentence" in msgs({"start": 0.0, "end": S2 + 1.2})
assert not msgs({"start": 0.0, "end": E2}), msgs({"start": 0.0, "end": E2})
print("one thought: ok")

# shorts captions stay clear of the apps' like/comment column (SH-SAFE-ZONES)
from clipengine import shorts  # noqa: E402
assert 1080 / 2 + shorts.CAP_MAX_PX / 2 <= 1080 - playbook.rule("SH-SAFE-ZONES")["right"]
ass = shorts.caption_ass([{"w": w, "s": i * 0.3, "e": i * 0.3 + 0.25} for i, w in
                          enumerate("someone just paid me".split())], 3.0)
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
assert len(msgs) == 3, msgs
late = {**tr, "sentences": sents[:-1] + [{**sents[-1], "e": 3600.0}]}         # in front of an hour it's too short as well
assert len([m for lvl, _, m in playbook.check_coldopen(bad, late) if lvl == "warn"]) == 4
# a short episode gets a short cold open; an hour keeps the top shows' numbers
assert playbook.coldopen_range(175)[:2] == (8.0, 21.0) and playbook.coldopen_range(3600)[:2] == (45, 90)
assert playbook.coldopen_range(None)[:2] == (45, 90)
_m = {"hook_length": 14, "offset": 14, "main_length": 175}
assert ("ok", "LF-COLDOPEN-LEN") in {(a, b) for a, b, _ in playbook.check_episode(_m)}
assert ("warn", "LF-COLDOPEN-LEN") in {(a, b) for a, b, _ in playbook.check_episode({**_m, "main_length": 3600})}


def _said(*lines):
    ws, ss, t = [], [], 0.0
    for k, ln in enumerate(lines):
        w0 = len(ws)
        for q in ln.split():
            ws.append({"w": q, "s": t, "e": t + 0.3})
            t += 0.4
        ss.append({"id": k, "s": ws[w0]["s"], "e": ws[-1]["e"], "w0": w0, "w1": len(ws) - 1})
        t += 1.0
    return {"words": ws, "sentences": ss}


_tr = _said("We open the shop tomorrow morning.", "I nearly closed it twice.", "It wasn't the money.", "It was fear of the crowd.")
_warn = lambda plan, tz=None: [m for a, _, m in playbook.check_coldopen(plan, _tr, tz) if a == "warn"]  # noqa: E731
_ask, _tell = {"bites": [{"s": 0}, {"s": 1}, {"s": 2}]}, {"bites": [{"s": 0}, {"s": 1}, {"s": 3}]}
assert not any("finished statement" in m for m in _warn(_ask)), "a denial leaves the question open"
assert any("finished statement" in m for m in _warn(_tell))
assert any("thumbnail" in m for m in _warn(_ask, {"thumbnail": "FEAR OF THE CROWD", "title": "We Open Tomorrow"}))
assert not any("thumbnail" in m or "title" in m for m in _warn(_ask, {"thumbnail": "I NEARLY QUIT", "title": "We Open Tomorrow"}))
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
sizes = quality.style_sizes(shorts.caption_ass(words, 4.0, hook_len=0))
lo, hi = playbook.rule("SH-CAPTION-SIZE")
assert sizes["Cap"] >= lo * shorts.H, sizes
assert episode._label("WHY WE BUILD APPS WITH AI EVERY SINGLE DAY") == "WHY WE BUILD APPS WITH AI EVERY SINGLE..."
print("caption size: ok")

# an opening that points at somebody the viewer hasn't met is flagged; a named one isn't
from clipengine.plancheck import points_back as _pb, names_in as _names
for _t in ("Ask them, how are they doing?", "And he said, the best people", "And that's exactly how it went", "So like, they go to the store"):
    assert _pb(_t.split()), _t
for _t in ("My son gets married this week", "The people who do the best", "If you just lock into that person", "I want you to teach me",
           "What if you do that every day?", "That was my friend and he", "It's not that I can flick it off"):
    assert _pb(_t.split()) is None or _t.startswith("That was"), _t
_w = [{"w": x} for x in "And then Sam points him out. Later on Sam points him out.".split()]
assert _names(_w) == {"sam"} and _pb("Sam met him there".split(), _names(_w)) is None and _pb("Ann points him out".split()) is None and _pb("Just ask him now".split()) == "him"
print("an opening a stranger can't place is flagged: ok")

# a name tag that says what the host tells later as news is flagged
from clipengine.plancheck import check_long as _cl
_ss = [{"id": 0, "s": 0.0, "e": 5.0, "text": "I'm Sam and this is my show."}, {"id": 1, "s": 20.0, "e": 25.0, "text": "I'm a full-time baker."}]
assert any("name tag" in x for x in _cl({"host_role": "Full-time baker"}, _ss))
assert not _cl({"host_role": ""}, _ss) and not _cl({"host_role": "Potter"}, _ss)
print("a name tag never gives the news away: ok")
