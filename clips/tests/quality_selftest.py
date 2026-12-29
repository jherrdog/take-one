"""Checks for the quality gate (clipengine.quality): a bad short is caught, fixes change the plan, READ ME."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import quality, shorts  # noqa: E402
from clipengine.media import probe  # noqa: E402

from scratch import scratch  # noqa: E402
tmp = Path(scratch())

# 1. the score: estimates, capped by the footage
ok = [{"id": "x", "label": "x", "level": "pass", "detail": ""}]
assert quality.score(ok, {})["score"] == 6.5
assert quality.score(ok, {"look": "studio", "voice": "mv7", "angles": [1], "cameras": 2})["score"] == \
    quality.score(ok, {"look": "studio", "voice": "mv7", "angles": [1, 2]})["score"], "one steady look isn't worth less"
st = quality.score(ok, {"look": "studio", "voice": "mv7", "angles": [1, 2]})
assert st["score"] == 8.0 and st["score"] <= st["ceiling"], st   # top ~8.3: never rounded up past it
assert quality.score([{"id": "badge", "label": "", "level": "fail", "detail": ""}], {})["hold_back"]
print("score: ok")

# 2. fixes change the edit, never his words
words = [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.3} for i, w in
         enumerate("So, here is the thing. I built an app last night. It works.".split())]
c, done = quality.apply_fixes({"start": 0.0, "end": 5.0, "hook": "I built an app"}, ["warmup"], words, None)
assert abs(c["pieces"][0][0] - (0.4 - 0.04)) < 1e-6 and done, (c, done)
c, done = quality.apply_fixes({"start": 0.0, "end": 5.0}, ["skip_first_line"], words, None)
assert abs(c["pieces"][0][0] - (2.0 - 0.05)) < 1e-6, c          # starts on "I built..."
c, done = quality.apply_fixes({"start": 0.0, "end": 5.0, "emphasis": [1]}, ["wider", "headroom", "narrow_captions"], words, None)
assert c["emph_zoom"] == 1.05 and c["headroom"] > shorts.HEADROOM and c["cap_chars"] < 19, c
print("fixes: ok")

# 3. a short with no face, a warm-up word and quiet sound is caught and held back
t = 16.0
cam = tmp / "cam.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={t + 2}",
                "-f", "lavfi", "-i", f"sine=f=220:d={t + 2}", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-shortest", str(cam)], check=True)
said = "So I built an app last night. It really works for us and for our whole family every day now.".split()
ws = [{"w": w, "s": 0.5 + i * 0.6, "e": 0.5 + i * 0.6 + 0.45} for i, w in enumerate(said)]
v = probe(cam)
clip = {"start": 0.3, "end": t, "title": "Gate test", "hook": "I built an app", "music": "none"}


def go(plan):
    return shorts.render_short(1, plan, [(v, 0.0)], cam, 0.0, ws, tmp / "work", tmp, "short-gate", log=lambda *a: None)


res = quality.checked_render(go, clip, ws, None, tmp, log=print, max_rerenders=1)
q = res["quality"]
lv = {c["id"]: c["level"] for c in q["checks"]}
assert lv["opening"] == "fail", lv            # no face on a test pattern
assert lv["badge"] == "pass", lv
assert lv["audio"] == "pass", q["checks"]     # the render lands -14 LUFS
assert q["fixed"] and not any("warm-up" in c["detail"] for c in q["checks"]), q   # "So" is gone after a re-render
assert res["held_back"] and (tmp / "Held back by the quality check" / res["file"]).exists()
_line = "Dialogue: 0,0:00:{:05.2f},0:00:{:05.2f},Cap,,0,0,0,,words"
for _starts, _lvl in (((0, 2, 4, 6, 8), "pass"), ((8,), "fail")):       # nothing captioned for the first 8 s: held back
    _r = quality.check(tmp / "Held back by the quality check" / res["file"], "\n".join(_line.format(x, x + 1.8) for x in _starts), ws, clip)
    assert {c["id"]: c["level"] for c in _r["checks"]}["silent"] == _lvl, (_starts, _r["checks"])
print("gate: caught and held back:", [c["label"] for c in q["checks"] if c["level"] == "fail"])

# 4. the READ ME, with the honest-estimate wording, never over a hand-written one
p = quality.write_readme(tmp, [res], "Test")
txt = p.read_text()
assert p.name == "READ ME FIRST.md" and "estimate" in txt and "held back" in txt.lower(), txt
(tmp / "READ ME FIRST.md").write_text("# written by hand")
assert quality.write_readme(tmp, [res]).name == "QUALITY CHECK.md"
print("readme: ok")
print("quality selftest ok")

# a first line the next one leans on is kept, even when the speaker looks away (first studio test, 12-28:
# "And this is my studio." was cut, and the short opened "I basically took two weeks and built it out")
t, words = 0.0, []
for tok in "And this is my studio. I basically took two weeks and built it out.".split():
    words.append({"w": tok, "s": t, "e": t + 0.3})
    t += 0.35
clip = {"start": 0.0, "end": t}
fixed, done = quality.apply_fixes(clip, ["skip_first_line"], words, None)
assert fixed.get("pieces", [[fixed["start"]]])[0][0] < 1.0, (fixed, done)
assert any("kept the opening line" in d for d in done), done
assert fixed.get("keep_opening"), fixed                       # so the re-check warns rather than holds it back
words2 = [dict(w) for w in words]
for w, tok in zip(words2[5:], "I learned more in one week than ten".split()):
    w["w"] = tok
fixed2, _ = quality.apply_fixes({"start": 0.0, "end": t}, ["skip_first_line"], words2, None)
assert fixed2["start"] > 1.5, fixed2                          # a line that stands alone: the look-away line goes
print("a first line the next one needs is kept; one it doesn't is left out: ok")

# the first word after a pause starts where the voice really starts (Whisper often puts it ~1 s early)
import numpy as np
# the top of a turned head is nearer the face box than a front-on one: the side camera isn't marked "cut off" for it
_f = {"y0": 200.0, "h": 540.0, "yaw": 0.8}
assert quality.crown(_f) > 4 and quality.crown({**_f, "yaw": 0.0}) < 4 and quality.crown({**_f, "y0": 120.0}) < 4
print("side-on heads measured as they are: ok")
from clipengine.transcribe import snap_onsets
sr = 16000
x = np.random.default_rng(1).normal(0, 0.0005, sr * 6).astype(np.float32)
tt = np.arange(len(x)) / sr
x[3 * sr:int(4.5 * sr)] += 0.2 * np.sin(2 * np.pi * 220 * tt[3 * sr:int(4.5 * sr)])
o = snap_onsets([{"w": "My", "s": 2.0, "e": 3.4}, {"w": "car", "s": 3.4, "e": 3.8}], x, sr)
assert abs(o[0]["s"] - 2.95) < 0.03 and o[1]["s"] == 3.4, o
assert snap_onsets([{"w": "My", "s": 2.95, "e": 3.4}], x, sr)[0]["s"] == 2.95
print("a word after a pause starts where the voice does, never earlier than Whisper said: ok")

# a word placed before a long pause that's really said after it moves after the pause; a sentence end doesn't
y = np.random.default_rng(2).normal(0, 0.0005, sr * 10).astype(np.float32)
tt = np.arange(len(y)) / sr
for a, b in ((1.0, 2.0), (6.0, 7.5)):                       # voice: "...flash." then (pause) "My car"
    y[int(a * sr):int(b * sr)] += 0.2 * np.sin(2 * np.pi * 220 * tt[int(a * sr):int(b * sr)])
ws = [{"w": "flash.", "s": 1.0, "e": 2.0}, {"w": "My", "s": 2.0, "e": 2.9}, {"w": "car", "s": 6.3, "e": 6.8},
      {"w": "gets", "s": 6.8, "e": 7.4}]
o = snap_onsets(ws, y, sr)
assert 5.9 <= o[1]["s"] <= 6.2 and o[1]["e"] == 6.3 and o[0]["s"] == 1.0, o
ws[1]["w"] = "do?"
assert snap_onsets(ws, y, sr)[1]["s"] == 2.0, "a sentence end was moved"
print("a word said after a pause (though placed before it) moves after the pause: ok")
