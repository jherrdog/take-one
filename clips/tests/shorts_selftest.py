"""Checks for the human-style shorts (clipengine.shorts): pacing, caption pages, a tiny render."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import shorts  # noqa: E402
from clipengine.media import probe  # noqa: E402

said = ("One week ago, I went to bed thinking the world was one way. Um, and today I wake up thinking "
        "the world is very different.").split()
words, t = [], 0.5
for w in said:
    words.append({"w": w, "s": t, "e": t + 0.28, "p": 0.9})
    t += 0.34 + (0.9 if w.endswith(".") else 0)       # a long pause after each sentence
sents = [{"id": 0, "s": words[0]["s"], "e": words[11]["e"]}, {"id": 1, "s": words[12]["s"], "e": words[-1]["e"]}]

segs = shorts.segments(words, 0.3, t, sentences=sents, end_hold=1.0)
assert len(segs) == 2, segs                                    # the long pause is cut
assert segs[0][1] - words[11]["e"] >= shorts.SENTENCE_TAIL - 0.01   # a breath after the finished sentence
assert segs[1][1] - words[-1]["e"] >= 0.99                     # a held beat at the very end
print("pacing: ok")

pages = [" ".join(x["w"] for x in p) for p in shorts.phrases(words)]
assert pages[0] == "One week ago,", pages
assert all(len(p.split()) <= 5 for p in pages), pages
assert not any(p.split()[-1].lower() in shorts.WEAK for p in pages if not p.endswith((".", ","))), pages
assert all("Um" not in p.split() for p in pages), pages
ass = shorts.caption_ass(words, t, ["different"], launch=True, last_word_end=words[-1]["e"])
assert "PASTOR BUILDS APPS" in ass and "different" in ass
print("captions:", " | ".join(pages))

# a tiny render: a 16:9 "camera" with a face-ish blob, audio, launch tag, badge
tmp = Path(tempfile.mkdtemp())
cam = tmp / "cam.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={t + 2:.1f}",
                "-f", "lavfi", "-i", f"sine=f=220:d={t + 2:.1f}", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-shortest", str(cam)], check=True)
v = probe(cam)
clip = {"start": 0.3, "end": t, "title": "Self test", "keywords": ["different"], "launch": True, "emphasis": [1]}
res = shorts.render_short(1, clip, [(v, 0.0)], cam, 0.0, words, tmp / "work", tmp, "short-selftest",
                          log=lambda *a, **k: None, sentences=sents)
out = probe(tmp / res["file"])
assert (out.width, out.height) == (1080, 1920), (out.width, out.height)
assert abs(out.duration - res["length"]) < 0.2, (out.duration, res["length"])
print(f"render: ok ({res['length']}s, {res['shots']} shots)")
print(json.dumps({k: res[k] for k in ("length", "jump_cuts", "shots", "style")}))
