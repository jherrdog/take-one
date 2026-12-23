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
assert all(len(p.split()) <= 8 for p in pages) and len(pages) <= 6, pages     # whole phrases
assert not any(p.split()[-1].lower() in shorts.WEAK for p in pages if not p.endswith((".", ","))), pages
assert all("Um" not in p.split() for p in pages), pages
ass = shorts.caption_ass(words, t, ["different"], launch=True, last_word_end=words[-1]["e"])
from clipengine.brand import SHOW_NAME
assert SHOW_NAME in ass and "different" in ass
print("captions:", " | ".join(pages))

# a cut between two words said in one breath lands in the quiet between them, not where the rough word time says
talk = Path(tempfile.mkdtemp()) / "talk.wav"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=3", "-af",
                "volume='if(between(t,1.05,1.09),0.001,1)':eval=frame", str(talk)], check=True)
run_on = [{"w": "ship", "s": 0.6, "e": 1.0}, {"w": "one", "s": 1.0, "e": 1.4}, {"w": "end.", "s": 2.0, "e": 2.4}]
cut = shorts.settle([(0.55, 1.0), (1.95, 2.8)], run_on, talk, 0.0)
assert 1.04 < cut[0][1] < 1.10 and cut[1] == (1.95, 2.8), cut
print("cuts land between words: ok")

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

# two cameras (the studio): B comes in on a new thought, never for the first or last line
long_said = ("This is the first thought and it runs a while. Here is the second thought that keeps going on. "
             "A third thought arrives right here for us. And the last line lands.").split()
lw, t2 = [], 0.4
for w in long_said:
    lw.append({"w": w, "s": t2, "e": t2 + 0.3, "p": 0.9})
    t2 += 0.36
shots = shorts.split_for_angles([{"s": 0.3, "e": t2, "emph": False}], lw)
ang = shorts.choose_angles(shots, True)
assert len(shots) >= 3 and ang[0] == 0 and ang[-1] == 0 and 1 in ang, (shots, ang)
print("angles:", ang)
camb = tmp / "camb.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"smptebars=s=1280x720:r=30:d={t2 + 2:.1f}",
                "-c:v", "libx264", "-preset", "ultrafast", str(camb)], check=True)
cama = tmp / "cama.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={t2 + 2:.1f}",
                "-f", "lavfi", "-i", f"sine=f=220:d={t2 + 2:.1f}", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-shortest", str(cama)], check=True)
lclip = {"start": 0.3, "end": t2, "title": "Two cams", "launch": False, "music": "none"}
hum = tmp / "hum.wav"     # his voice stand-in plus a 60 Hz furnace hum and its harmonic
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f=440:d={t2 + 2:.1f}",
                "-f", "lavfi", "-i", f"sine=f=60:d={t2 + 2:.1f}", "-f", "lavfi", "-i", f"sine=f=180:d={t2 + 2:.1f}",
                "-filter_complex", "[0]volume=0.0[a];[1]volume=0.05[b];[2]volume=0.03[c];[a][b][c]amix=3:normalize=0",
                str(hum)], check=True)
assert "bandreject" in shorts.hum_notches(hum, 0, 3), "hum not found"
res2 = shorts.render_short(2, lclip, [(probe(cama), 0.0)], cama, 0.0, lw, tmp / "work", tmp, "short-twocam",
                           log=lambda *a, **k: None, angle_b=[(probe(camb), 0.0)])
assert res2["angles"] == [1, 2] and res2["look"] == "studio" and res2["voice"] == "mv7", res2
print("two cameras: ok", res2["shots"], "shots")
