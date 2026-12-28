"""Quick checks that need no speech model: camera sync, captions, timeline."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import captions, fcpxml  # noqa: E402
from clipengine.media import probe  # noqa: E402
from clipengine.render import _write_wav  # noqa: E402
from clipengine.sync import find_offset  # noqa: E402

from scratch import scratch  # noqa: E402
tmp = Path(scratch())
sr = 48000
rng = np.random.default_rng(0)
# 40 s of bursty "speech-like" noise with a clap at 2 s
x = np.zeros(sr * 40, dtype=np.float32)
for s in rng.uniform(0, 39, 120):
    i = int(s * sr)
    n = int(rng.uniform(0.08, 0.4) * sr)
    x[i:i + n] += 0.2 * rng.standard_normal(n).astype(np.float32) * np.hanning(n).astype(np.float32)
x[2 * sr:2 * sr + 2000] += 0.9 * rng.standard_normal(2000).astype(np.float32) * np.exp(-np.arange(2000) / 300)
_write_wav(tmp / "a.wav", x)
lag = 3.217   # the second phone started 3.217 s earlier, so its clock reads ahead
y = np.concatenate([0.3 * rng.standard_normal(int(lag * sr)).astype(np.float32) * 0.05, x * 0.6])
y = y + 0.01 * rng.standard_normal(len(y)).astype(np.float32)
_write_wav(tmp / "b.wav", y)
for name in ("a", "b"):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=30", "-i",
                    str(tmp / f"{name}.wav"), "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                    str(tmp / f"{name}.mp4")], check=True)
off, conf = find_offset(tmp / "a.mp4", tmp / "b.mp4", tmp)
print(f"sync: found {off:+.3f}s (expected {lag:+.3f}), strength {conf:.1f}")
assert abs(off - lag) < 0.03, off
assert conf > 6

words = [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.3, "p": 0.9} for i, w in enumerate("Here's the thing, um, nobody tells you that.".split())]
ass = captions.build_ass(words, 0.0, 4.0, "A test title")
assert "Dialogue" in ass and "UM" not in ass.split("[Events]")[1]
print("captions: ok")

v = probe(tmp / "a.mp4")
xml = fcpxml.build("Self test", v, v, 1.5, None, None, None, [], tmp, [], [{"t": 3.0, "label": "Good bit", "kind": "good"}])
(tmp / "t.fcpxml").write_text(xml)
dtd = Path(__file__).resolve().parents[2] / "Tests" / "FCPXMLv1_9.dtd"
if dtd.exists() and subprocess.run(["which", "xmllint"], capture_output=True).returncode == 0:
    subprocess.run(["xmllint", "--noout", "--dtdvalid", str(dtd), str(tmp / "t.fcpxml")], check=True)
    print("timeline: valid FCPXML 1.9")

# screen-recording cut-ins: matching, speed ramp, rendering (no speech model: narration given as words)
from clipengine import broll  # noqa: E402
scr = tmp / "screen.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=640x400:r=30:d=40", "-vf",
                "drawbox=x=40:y=40:w=200:h=80:c=red:t=fill:enable='gte(t,20)',"
                "drawbox=x=300:y=200:w=4:h=4:c=black:t=fill:enable='lt(mod(t,1),0.5)*lt(t,18)'",
                "-c:v", "libx264", "-preset", "ultrafast", str(scr)], check=True)
src = broll.find_sources([scr])[0]
work = tmp / "screenwork"
work.mkdir()
idx = broll.index_source(src, work, "small.en", log=lambda *a, **k: None)
said = "okay asking claude for the prayer board now the code streams for a while and there it is the prayer board works"
idx["words"] = [{"w": w, "s": 1 + i * 0.9, "e": 1.5 + i * 0.9} for i, w in enumerate(said.split())]
idx["words"][-4:] = [{**w, "s": 20.5 + k * 0.4, "e": 20.8 + k * 0.4} for k, w in enumerate(idx["words"][-4:])]
idx["keys"] = broll._key_moments(__import__("numpy").arange(len(idx["frac"])) / broll.ACT_FPS,
                                 __import__("numpy").array(idx["frac"]), [], idx["words"])
assert any(abs(k["t"] - 20.25) < 1 and k["kind"] == "change" for k in idx["keys"]), idx["keys"]
sents = [{"id": 0, "s": 0, "e": 3, "text": "Welcome back to the show."},
         {"id": 1, "s": 3, "e": 7, "text": "Then the prayer board finally works, there it is."},
         {"id": 2, "s": 7, "e": 10, "text": "That still gets me."}]
ins = broll.match([idx], sents, [], set(), lambda a, b: sents[b]["e"] - sents[a]["s"])
assert len(ins) == 1 and ins[0]["sentence"] == 1 and abs(ins[0]["at"] - 20.25) < 1.5, ins
assert ins[0]["label"] == "IT WORKS", ins
ts, ff, speed = broll.time_map(idx, ins[0]["at"], 6.0, broll.HOLD_SHARE["IT WORKS"])
assert len(ts) == 180 and ff > 1 and speed > 1.5 and all(a <= b for a, b in zip(ts, ts[1:])), (ff, speed)
info = broll.render_insert(idx, ins[0]["at"], 2.0, "IT WORKS", tmp / "cut.mp4", work)
assert abs(probe(tmp / "cut.mp4").duration - 2.0) < 0.1, info
print(f"screen cut-ins: ok (lands at {ins[0]['at']}s, fast-forward {speed:.1f}x)")
print("all good")

# filming viewer cue markers: the clap in a.mp4 is at 2 s; viewer time 0 = the clap
from clipengine import cues  # noqa: E402
clap_t, strength = cues.find_clap(tmp / "a.mp4", tmp / "cuework")
print(f"cues: clap found at {clap_t:.2f}s (strength {strength:.1f})")
assert abs(clap_t - 2.0) < 0.05, clap_t
sents = [{"id": i, "s": 2.5 + i * 3.0, "e": 4.5 + i * 3.0, "text": f"line {i}"} for i in range(12)]
take = {"clapAt": 1, "cues": [{"t": 0.9, "chapter": ""}, {"t": 2.0, "chapter": "Hello"},
                              {"t": 3.0, "chapter": "Why"}, {"t": 30.0, "chapter": "Pitch an App"}],
        "marks": [{"t": 10.0, "kind": "good", "beat": "why"}]}
ch = cues.chapters(take, clap_t, sents, min_gap=0.5)
assert [n for _, n in ch] == ["Hello", "Why", "Pitch an App"], ch
assert ch[-1][0] == 10, ch   # 2 + 30 - 2 = 30 s -> first sentence starting at or after 30 s is id 10 (32.5 s)
assert cues.marks(take, clap_t)[0]["t"] == round(clap_t + 10.0, 2)
print("cues: chapters and marks ok")
