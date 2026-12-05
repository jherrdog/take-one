"""Quick checks that need no speech model: camera sync, captions, timeline."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import captions, fcpxml  # noqa: E402
from clipengine.media import probe  # noqa: E402
from clipengine.render import _write_wav  # noqa: E402
from clipengine.sync import find_offset  # noqa: E402

tmp = Path(tempfile.mkdtemp())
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
print("all good")
