"""Music with a point, and an ending that lands: the last word is whole and the picture holds while the music
rings out; the music climbs at every turn, lets go under the key line and opens up right after it; and the
quality gate's music check (felt under the words, never over them)."""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import quality, score, shorts  # noqa: E402


words = [{"w": "This", "s": 10.0, "e": 10.3}, {"w": "matters.", "s": 10.35, "e": 10.9},
         {"w": "And", "s": 10.95, "e": 11.2}, {"w": "then", "s": 11.25, "e": 11.5}]
# they run straight on into "And": the picture stops before it, and is held while the music rings out
segs, held = shorts.end_beat([(9.9, 10.87)], words, 1.9)
assert abs(segs[-1][1] - 10.94) < 0.01, segs         # "matters." is whole, "And" never starts
assert abs(segs[-1][1] + held - 12.8) < 0.01, held
segs, held = shorts.end_beat([(9.9, 12.0)], words[:2], 1.9)
assert segs == [(9.9, 12.0)] and abs(held - 0.8) < 0.01, (segs, held)
print("end beat: the last word is whole, the next is never heard, the rest is held: ok")


def db(x, a, b):
    return 20 * np.log10(np.sqrt((x[int(a * score.SR):int(b * score.SR)] ** 2).mean()) + 1e-9)


for mood in score.MOODS:
    x = score.story_music(40.0, [10.0, 20.0], (30.0, 33.0), 38.0, mood)
    assert x.shape == (40 * score.SR, 2) and 0.2 < np.abs(x).max() < 0.8, x.shape
    hook, middle, top, key, answer = db(x, 1, 6), db(x, 11, 19), db(x, 21, 29), db(x, 31, 33), db(x, 33.2, 37)
    assert hook < middle < top < answer, (mood, hook, middle, top, answer)
    assert key < top - 5 and answer > key + 8, (mood, top, key, answer)
    print(f"{mood}: climbs {hook:.0f} -> {middle:.0f} -> {top:.0f} dB, lets go to {key:.0f} under the key line, "
          f"opens up to {answer:.0f}: ok")
assert np.array_equal(score.story_music(8.0, [], (5.0, 7.0), 7.0), score.story_music(8.0, [], (5.0, 7.0), 7.0, "unknown"))
print("a very short one and an unknown mood play, and the same short always gets the same music: ok")
steps = score.stages([], 40.0)
assert len(steps) >= 4 and steps[-1][2] == score.STAGES - 1, steps
print("a story with no planned turns still climbs: ok")

tmp = Path(tempfile.mkdtemp())


def tone(path, freq, db):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f={freq}:d=6", "-af",
                    f"volume={db}dB", "-ac", "2", "-ar", "48000", str(path)], check=True)


tone(tmp / "voice.wav", 220, -3)
tone(tmp / "music.wav", 330, -15)


def music_check(gain):
    mu = {"voice_stem": str(tmp / "voice.wav"), "music_stem": str(tmp / "music.wav"), "music_gain_db": gain,
          "music_gap": 9.0, "talk_end": 5.0}
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=1080x1920:d=6", "-i",
                    str(tmp / "voice.wav"), "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp / "v.mp4")],
                   check=True)
    rep = quality.check(tmp / "v.mp4", None, None, {"_music": mu}, {})
    return next(c for c in rep["checks"] if c["id"] == "music")


c = music_check(3)
assert c["level"] == "pass", c
c = music_check(9)
assert c["level"] == "fail" and c.get("fix") == "music_down", c
c = music_check(-6)
assert c["level"] == "warn", c
print("music check: 9 dB under passes, 3 dB under fails (turned down), 18 dB under is too quiet to feel: ok")
fixed, done = quality.apply_fixes({"start": 0, "end": 5, "music_db": 0}, ["music_down", "longer_end"], [], None)
assert fixed["music_db"] == -3 and fixed["end_beat"] == 1.2, fixed
print("fixes: music down 3 dB, longer end beat: ok")
print("ALL OK")
