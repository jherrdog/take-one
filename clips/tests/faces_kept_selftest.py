"""Self-test: a recording is looked through once. The sparse look gives the same pictures' worth of answers as the
slow one, its answers are kept, a changed file under the same name is looked at again, and a recording whose whole
pictures are far apart falls back to the slow way."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import media, reframe, shorts  # noqa: E402


def clip(p, gap, seconds=8):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=640x360:r=30:d={seconds}", "-c:v", "libx264",
                    "-preset", "ultrafast", "-g", str(gap), "-keyint_min", str(gap), "-sc_threshold", "0", "-pix_fmt", "yuv420p", str(p)],
                   check=True)


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    clip(d / "a.mp4", 15)
    assert abs(media.key_gap(d / "a.mp4") - 0.5) < 0.05, media.key_gap(d / "a.mp4")
    assert "nokey" in media.fast_look(d / "a.mp4", 0.5)
    slow = [t for t, _ in media.gray_frames(d / "a.mp4", 0, 8, 0.5)]
    fast = [t for t, _ in media.gray_frames(d / "a.mp4", 0, 8, 0.5, fast=True)]
    assert abs(len(slow) - len(fast)) <= 1 and fast[:3] == slow[:3], (slow, fast)
    clip(d / "far.mp4", 300, 12)
    assert media.fast_look(d / "far.mp4", 0.5) == [], "whole pictures 10 s apart: the slow way"

    calls = []
    real = reframe.track
    reframe.track = lambda *a, **k: calls.append(1) or [(0.0, (0.5, 0.4, 0.2)), (2.0, None)]
    one = reframe.whole_track(d / "a.mp4", 8, 0.5, d / "keep")
    two = reframe.whole_track(d / "a.mp4", 8, 0.5, d / "keep")
    assert one == two == [(0.0, (0.5, 0.4, 0.2)), (2.0, None)] and len(calls) == 1, "looked at once"
    clip(d / "a.mp4", 15, 9)                                 # a new recording under the old name
    os.utime(d / "a.mp4", (1, 1))
    reframe.whole_track(d / "a.mp4", 9, 0.5, d / "keep")
    assert len(calls) == 2, "a changed file is looked at again"
    reframe.track = real

    v = media.probe(d / "a.mp4")
    p1 = shorts.pose_frames([(v, 0.0)], 1.0, 4.0, 10, keep=d / "keep")
    p2 = shorts.pose_frames([(v, 0.0)], 1.0, 4.0, 10, keep=d / "keep")
    assert p1.keys() == p2.keys() and all(np.array_equal(p1[k], p2[k]) for k in p1) and len(p1) >= 30, len(p1)
# a saved shot is used again only when it is the same shot
with tempfile.TemporaryDirectory() as d:
    a, b = Path(d) / "a.mp4", Path(d) / "b.mp4"
    a.write_bytes(b"one")
    b.write_bytes(b"three")
    one = media.shot_name(["ffmpeg", "-ss", "1.0"], a)
    assert one == media.shot_name(["ffmpeg", "-ss", "1.0"], a)
    assert len({one, media.shot_name(["ffmpeg", "-ss", "1.1"], a), media.shot_name(["ffmpeg", "-ss", "1.0"], b)}) == 3
    a.write_bytes(b"changed")
    assert one != media.shot_name(["ffmpeg", "-ss", "1.0"], a), "a new recording under the old name is a new shot"
# several at once: all of them run, and a failure is never swallowed
done = []
media.together([lambda i=i: done.append(i) for i in range(20)], 4)
assert sorted(done) == list(range(20))
for n in (1, 4):
    try:
        media.together([lambda: None, lambda: 1 / 0, lambda: None], n)
        raise SystemExit("a failed shot went by in silence")
    except ZeroDivisionError:
        pass
print("faces kept selftest ok")
