"""Music that moves a short, and an ending that lands: the end beat after the last word (their next words
faded, never cut mid-word or captioned), music that builds toward the best line and lands on the last
word, and the quality gate's music check (felt under the words, never over them)."""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import coldopen as co, quality, shorts  # noqa: E402


class V:
    duration = 60.0


words = [{"w": "This", "s": 10.0, "e": 10.3}, {"w": "matters.", "s": 10.35, "e": 10.9},
         {"w": "And", "s": 10.95, "e": 11.2}, {"w": "then", "s": 11.25, "e": 11.5}]
# they run straight on into "And": the old cut ended ~0.05 s after "matters."
segs, mute = shorts.end_beat([(9.9, 11.0)], words, [(V(), 0.0)], 0.8)
assert abs(segs[-1][1] - 11.7) < 0.01, segs
assert mute is not None and 10.9 < mute <= 10.951, mute   # the fade starts 0.04 s before this
print(f"end beat: the piece now runs to {segs[-1][1]:.2f} s, his next word faded at {mute:.2f} s: ok")
segs, mute = shorts.end_beat([(9.9, 12.0)], words[:2], [(V(), 0.0)], 0.8)
assert segs == [(9.9, 12.0)] and mute is None
print("a piece that already has its beat is left alone: ok")

sc = co.story_score(20.0, peak_at=12.0, end_at=18.0, mood="lift")
piano = sorted(e[0] for e in sc.ev if e[1] == 1 and e[2] == co.PIANO)
early = sum(1 for t in piano if t < sc.tick(4.0))
late = sum(1 for t in piano if sc.tick(12.0) <= t < sc.tick(16.0))
assert late > early, (early, late)
assert any(e[1] == 1 and e[2] == co.BASS and e[0] >= sc.tick(17.9) for e in sc.ev), "no landing chord"
assert not any(e[1] == 1 and e[2] == co.BASS and e[0] < sc.tick(5.0) for e in sc.ev), "pulse under the first lines"
print(f"story score: piano moves faster as it builds ({early} -> {late} notes per 4 s), lands on the last word: ok")
for mood in ("tension", "tender", "unknown"):
    co.story_score(10.0, 6.0, 9.0, mood)
# the motif answers in the pauses, never in a short one, and not twice within a few seconds
base, ans = (co.story_score(20.0, 12.0, 18.0, "tender", g) for g in (None, [(3.0, 0.9), (5.0, 0.9), (9.0, 0.3), (11.0, 0.8)]))
def count(s): return sum(len(v) if hasattr(v, "__len__") else 0 for v in vars(s).values())
assert count(ans) > count(base), "no answer in the pauses"
assert count(co.story_score(20.0, 12.0, 18.0, "tender", [(9.0, 0.3)])) == count(base), "answered in a short pause"
print("every mood (and an unknown one) composes: ok")

from scratch import scratch  # noqa: E402
tmp = Path(scratch())


def tone(path, freq, db):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f={freq}:d=6", "-af",
                    f"volume={db}dB", "-ac", "2", "-ar", "48000", str(path)], check=True)


tone(tmp / "voice.wav", 220, -3)
tone(tmp / "music.wav", 330, -15)


def music_check(gain):
    mu = {"voice_stem": str(tmp / "voice.wav"), "music_stem": str(tmp / "music.wav"), "music_gain_db": gain,
          "music_gap": 12.0, "talk_end": 5.0}
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=1080x1920:d=6", "-i",
                    str(tmp / "voice.wav"), "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp / "v.mp4")],
                   check=True)
    rep = quality.check(tmp / "v.mp4", None, None, {"_music": mu}, {})
    return next(c for c in rep["checks"] if c["id"] == "music")


c = music_check(0)
assert c["level"] == "pass", c
c = music_check(9)
assert c["level"] == "fail" and c.get("fix") == "music_down", c
c = music_check(-12)
assert c["level"] == "warn", c
print("music check: 12 dB under passes, 3 dB under fails (turned down), 24 dB under is too quiet to feel: ok")
fixed, done = quality.apply_fixes({"start": 0, "end": 5, "music_db": 0}, ["music_down", "longer_end"], [], None)
assert fixed["music_db"] == -3 and fixed["end_beat"] == 1.2, fixed
print("fixes: music down 3 dB, longer end beat: ok")
# a line said into silence: the music stops for it and comes back
import numpy as np  # noqa: E402
with tempfile.TemporaryDirectory() as _d:
    _d = Path(_d)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=200:duration=20", "-af", "volume=0.3",
                    "-ar", "48000", str(_d / "v.wav")], check=True)
    _m = shorts.music_bed(20.0, _d / "v.wav", _d, 16.0, 19.0, "tender", hush=[(7.6, 10.7)])
    _x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(_m["file"]), "-ac", "1", "-ar", "8000", "-f", "f32le",
                                       "-"], capture_output=True).stdout, np.float32)
    _r = lambda a, b: float(np.sqrt(np.mean(_x[int(a * 8000):int(b * 8000)] ** 2)))  # noqa: E731
    assert _r(8.2, 10.2) < 0.02 * _r(4, 7) and _r(12, 14) > 0.5 * _r(4, 7), (_r(4, 7), _r(8.2, 10.2), _r(12, 14))
_oc = shorts.on_clip(10.0, 14.0, [(5.0, 9.0, 0.0), (10.3, 12.0, 4.0), (12.5, 13.7, 5.7)])      # trimmed pieces
assert np.allclose(_oc, (4.0, 6.9)), _oc
assert shorts.on_clip(20.0, 21.0, [(5.0, 9.0, 0.0)]) is None
_w = [{"w": "How", "s": 1.0, "e": 1.3}, {"w": "long?", "s": 3.5, "e": 3.9}, {"w": "Next.", "s": 6.0, "e": 6.4}]
assert np.allclose(shorts.held_silence(_w, [(1.0, 3.9)]), [(1.4, 3.45)]), "silent inside the held line, not after it"
assert shorts.held_silence(_w, [(1.0, 3.2)]), "the transcript ended the line before its last word was said"
assert shorts.held_silence(_w, []) == []
from clipengine import episode as _ep  # noqa: E402
_hw = [{"w": "me.", "s": 4.0, "e": 5.0}, {"w": "I", "s": 8.4, "e": 8.6}]
assert abs(_ep.hush_end(5.0, _hw) - 8.3) < 0.01, "they hold the pause: the music waits with them"
assert abs(_ep.hush_end(5.0, [_hw[0], {"w": "I", "s": 5.8, "e": 6.0}]) - 5.9) < 0.01, "no pause: back soon after"
assert abs(_ep.hush_end(5.0, _hw[:1]) - 5.9) < 0.01
print("hush: ok")

# an episode's music follows its chapters: it builds, lands, and starts back again
import numpy as np  # noqa: E402
secs = [(0.0, 40.0, "lift"), (40.0, 70.0, "tender"), (70.0, 400.0, "tender")]
ps = co.passages(secs)
assert ps[0] == (0.0, 40.0, "lift") and all(20 < b - a < 60 for a, b, _ in ps) and ps[-1][1] == 400.0, ps
ep_sc = co.episode_score(412.0, secs, [(10.0, 0.9), (55.0, 1.0)], 400.3)
on = [(e[0] / ep_sc.TPB, e[2]) for e in ep_sc.ev if e[1] == 1]
assert max(t for t, _ in on) < 412.5 and any(t > 401 for t, _ in on), "music under the outro too"
assert any(ch == co.BASS and 20 < t < 38 for t, ch in on) and not any(ch == co.BASS and 42 < t < 66 for t, ch in on), \
    "a pulse in the lift, none in the tender part"
cv = co.episode_curve(412 * co.SR, secs, 400.0)
assert cv[2 * co.SR] < -4 and cv[36 * co.SR] == 0 and cv[41 * co.SR] < -4 and cv[405 * co.SR] == 0
print("episode music: follows the chapters: ok")
print("ALL OK")
