"""Self-test: change a plan, make it again in the same folder, and what comes out is the new plan's: the same as if it
had been made from nothing. (Found 2026-12-28: episode shots were saved by number, so a changed episode could keep the
old picture under its new sound.) Checked for the episode, a short, the cold open, the thumbnail and the runner."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import coldopen, episode, publish, run as runner, shorts, thumbnail  # noqa: E402
from clipengine.media import probe  # noqa: E402

from scratch import scratch  # noqa: E402
tmp = Path(scratch())
SR = 48000


def recording(p: Path, length=30):
    """A picture that gets lighter by the second, so any frame says when it was filmed; a tone for every word."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s=320x180:r=30:d={length}",
                    "-f", "lavfi", "-i", f"sine=frequency=180:sample_rate={SR}:duration={length}", "-filter_complex",
                    "[0:v]geq=lum='30+floor(N/30)*6':cb=128:cr=128[v];"
                    "[1:a]volume='if(lt(mod(t,3),2.4)*lt(mod(t,0.4),0.33),0.4,0.0005)':eval=frame[a]",
                    "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-g", "15",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True)


def light(p: Path, fps=2) -> np.ndarray:
    """How light the picture's lower middle is, twice a second."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vf", f"fps={fps},crop=iw/3:ih/6:iw/3:ih*0.55,scale=8:8",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(r, np.uint8).reshape(-1, 64).astype(float).mean(1)


def same(a: np.ndarray, b: np.ndarray) -> bool:
    return len(a) == len(b) and float(np.abs(a - b).max()) < 2.5


cam = tmp / "cam.mp4"
recording(cam)
# ten lines of five words, one every three seconds
words, sents = [], []
for i in range(10):
    for k, w in enumerate("this is line number %d. " .__mod__(i).split() + []):
        words.append({"w": w, "s": round(3 * i + 0.4 * k, 2), "e": round(3 * i + 0.4 * k + 0.33, 2)})
    sents.append({"id": i, "s": 3.0 * i, "e": words[-1]["e"], "w0": 5 * i, "w1": 5 * i + 4, "text": f"this is line number {i}."})
transcript = {"words": words, "sentences": sents, "duration": 30.0}


def folder(name: str) -> Path:
    d = tmp / name / "Clips"
    d.mkdir(parents=True)
    (d / "transcript.json").write_text(json.dumps(transcript))
    return d


def make_episode(d: Path, drop: list[int]) -> np.ndarray:
    (d / "episode.json").write_text(json.dumps({"title": "A test", "drop_sentences": drop, "chapters": [[0, "One"]]}))
    code = episode.main([str(cam), "--clips", str(d), "--plan", str(d / "episode.json"), "--no-open", "--no-outro",
                         "--no-screen", "--no-journey"])
    assert not code, code
    return light(d / "episode.mp4")


a = folder("same")
first = make_episode(a, [5, 6, 7, 8, 9])
again = make_episode(a, [0, 1, 2, 3, 4])                      # same folder, the other half of the recording
fresh = make_episode(folder("fresh"), [0, 1, 2, 3, 4])
assert not same(first, again), "the remade episode still shows the old picture"
assert same(again, fresh), ("a remade episode isn't the one its plan makes", again, fresh)
print("episode: a changed plan changes the picture: ok")


def make_short(work: Path, start: float, end: float) -> np.ndarray:
    out = work.parent / "out"
    out.mkdir(exist_ok=True, parents=True)
    r = shorts.render_short(1, {"start": start, "end": end, "title": "t", "mood": "lift"}, [(probe(cam), 0.0)], cam, 0.0, words, work,
                            out, "s", log=lambda *x: None, sentences=sents)
    return light(out / r["file"])


first = make_short(tmp / "s-same" / ".work", 0.0, 8.0)
again = make_short(tmp / "s-same" / ".work", 18.0, 26.0)
fresh = make_short(tmp / "s-fresh" / ".work", 18.0, 26.0)
assert not same(first, again) and same(again, fresh), "a remade short isn't the one its plan makes"
print("short: a changed plan changes the picture: ok")


def make_open(d: Path, ids: list[int]) -> np.ndarray:
    (d / "coldopen.json").write_text(json.dumps({"bites": [{"s": i} for i in ids], "title_lines": ["A", "test"]}))
    assert not coldopen.main([str(cam), "--clips", str(d), "--plan", str(d / "coldopen.json")])
    return light(d / "hook-cold-open.mp4")


first = make_open(a, [0, 1])
again = make_open(a, [7, 8])
fresh = make_open(tmp / "fresh" / "Clips", [7, 8])
assert not same(first, again) and same(again, fresh), "a remade cold open isn't the one its plan makes"
print("cold open: a changed plan changes the picture: ok")

assert shorts.within(-0.07, 2.67, [(0.0, 30.0)]) == (0.0, 2.67) and shorts.within(28.0, 30.4, [(0.0, 30.0)]) == (28.0, 30.0)

# the thumbnail: made again when its plan changes, never when a person has put their own there
(a / "clips.json").write_text(json.dumps({"source": str(cam), "clips": []}))
root = a.parent
(root / "Episode").mkdir()
made = []


def fake(video, clips, out, w=None, at=None, log=print, style="story"):
    made.append(w)
    out.write_bytes(f"picture of {w}".encode())
    return out


real, thumbnail.make = thumbnail.make, fake
parts = {"thumbnail": None, "clips_report": a / "clips.json"}
png = publish.auto_thumbnail(root, parts, {"thumbnail": "ONE"}, lambda *x: None)
parts["thumbnail"] = png
assert png and not publish.thumbnail_outdated(root, parts, {"thumbnail": "ONE"})
assert publish.thumbnail_outdated(root, parts, {"thumbnail": "TWO"}), "new words, same old thumbnail"
png.write_bytes(b"their own picture")
assert not publish.thumbnail_outdated(root, parts, {"thumbnail": "TWO"}), "a person's own thumbnail is theirs"
thumbnail.make = real
print("thumbnail: follows its plan, and leaves a person's own alone: ok")

# the runner: a plan put back with an older date is still a different plan
r = runner.Run(tmp / "same")
plan, out = a / "episode.json", a / "episode.mp4"
os.utime(plan, (time.time() - 500, time.time() - 500))
assert not r.needs("full episode", out, plan), "nothing changed, and an episode from before this check is trusted"
assert r.step("full episode", [sys.executable, "-c", "pass"])
assert not r.needs("full episode", out, plan)
plan.write_text(plan.read_text().replace("A test", "B test"))
os.utime(plan, (time.time() - 900, time.time() - 900))
assert not runner.stale(out, plan) and r.needs("full episode", out, plan), "an older date hid a changed plan"
print("runner: a changed plan is seen whatever its date: ok")
shutil.rmtree(tmp)
print("ALL OK")
