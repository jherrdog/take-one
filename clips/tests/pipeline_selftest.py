"""Shoot-day checks (no speech model): the pieces that turn a real episode shoot into clips.

On shoot day the cameras are two iPhones and Take One records the Mac screen and the mic. These checks
build a tiny fake shoot like that and make sure the clip engine finds and lines everything up.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import cues, episode, journey, moments, phones  # noqa: E402
from clipengine.__main__ import NeedPhones, read_markers, resolve_inputs, start_after_clap  # noqa: E402
from clipengine.render import _write_wav  # noqa: E402

from scratch import scratch  # noqa: E402
tmp = Path(scratch())
os.environ["HOME"] = str(tmp / "home")
(tmp / "home" / "Downloads").mkdir(parents=True)
sr = 48000
rng = np.random.default_rng(1)


def speechy(sec: float, clap_at: float | None) -> np.ndarray:
    x = 0.002 * rng.standard_normal(int(sec * sr)).astype(np.float32)
    for s in rng.uniform(clap_at + 1 if clap_at else 0, sec - 1, int(sec * 2)):
        i, n = int(s * sr), int(rng.uniform(0.08, 0.35) * sr)
        x[i:i + n] += 0.25 * rng.standard_normal(n).astype(np.float32) * np.hanning(n).astype(np.float32)
    if clap_at is not None:
        i = int(clap_at * sr)
        x[i:i + 1500] += 0.95 * rng.standard_normal(1500).astype(np.float32) * np.exp(-np.arange(1500) / 250)
    return x


def video(path: Path, audio: np.ndarray, when: str | None, color="gray"):
    _write_wav(path.with_suffix(".wav"), audio)
    meta = ["-metadata", f"creation_time={when}"] if when else []
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30", "-i",
                    str(path.with_suffix(".wav")), "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", *meta, str(path)], check=True)
    path.with_suffix(".wav").unlink()


# --- a shoot: A rolls first, B 10 s later, Take One 20 s later, clap at 25 s on A's clock ---
ep = tmp / "Movies" / "My Show" / "Episode 1 - Test"
raw = ep / "Raw"
take = raw / "Take 2026-12-09 11.31.00"
take.mkdir(parents=True)
a = speechy(70, 25.0)
video(raw / "A001_12091130_C001.mov", a, "2026-12-09T16:30:40Z")
video(tmp / "home" / "Downloads" / "B001_12091130_C001.mov", a[10 * sr:] * 0.6, "2026-12-09T16:30:50Z", "blue")
video(tmp / "home" / "Downloads" / "IMG_0001.MOV", speechy(40, None), "2026-12-01T10:00:00Z", "red")  # old video
_write_wav(take / "mic.wav", a[20 * sr:])
video(take / "screen.mov", a[20 * sr:] * 0, None, "white")
(take / "take.json").write_text(json.dumps({
    "date": "2026-12-09T16:31:00Z", "duration": 50.0, "fps": 30, "folderName": take.name, "title": take.name,
    "screenFile": "screen.mov", "screenWidth": 320, "screenHeight": 180, "micFile": "mic.wav",
    "fcpxmlFile": "t.fcpxml",
    "markers": [{"id": "1", "kind": "note", "time": 6.0, "title": "Cold open"},
                {"id": "2", "kind": "good", "time": 30.0},
                {"id": "3", "kind": "note", "time": 32.0, "title": "Pitch an App"}]}))

# 1. phones: B is fetched from Downloads, the week-old video is left alone, A comes first
found = phones.find(take, json.loads((take / "take.json").read_text()), log=lambda *a, **k: None)
assert [p.name for p in found] == ["A001_12091130_C001.mov", "B001_12091130_C001.mov"], found
assert (raw / "B001_12091130_C001.mov").exists() and (tmp / "home" / "Downloads" / "IMG_0001.MOV").exists()
print("phones: A and B found, B moved in from Downloads, old video left alone")


class Args:
    input, angle2, audio, title = str(take), None, None, None


main, a2, audio, markers, title = resolve_inputs(Args)
assert main.name.startswith("A001") and a2.name.startswith("B001") and audio.name == "mic.wav"
assert not Args.audio_in_sync
assert [m.get("cue") for m in markers] == ["Cold open", None, "Pitch an App"], markers
print("inputs: phone A is the main camera, B the second angle, Take One's mic the sound; cue names kept")

# 2. no phones yet: a friendly stop, not a crash
empty = tmp / "Movies" / "My Show" / "Episode 2" / "Raw" / "Take 2026-12-10 09.00.00"
empty.mkdir(parents=True)
(empty / "take.json").write_text(json.dumps({**json.loads((take / "take.json").read_text()),
                                              "date": "2026-12-10T14:00:00Z"}))
Args.input = str(empty)
try:
    resolve_inputs(Args)
    raise AssertionError("expected NeedPhones")
except NeedPhones as e:
    assert e.code == 3
print("no phones yet: asks for them (exit 3)")

# 3. the clap: found on A, and words before it never start a clip
t, strength = cues.find_clap(main, tmp / "w")
assert abs(t - 25.0) < 0.05 and strength > 12, (t, strength)
words = [{"w": "rolling?", "s": 20.0, "e": 20.5, "p": 0.9}, {"w": "Okay.", "s": 24.8, "e": 25.2, "p": 0.2}] + \
        [{"w": w, "s": 26 + i * 0.4, "e": 26.3 + i * 0.4, "p": 0.9} for i, w in enumerate("So here is the thing.".split())]
from clipengine.transcribe import sentences  # noqa: E402
tr = {"duration": 70, "words": words, "sentences": sentences(words)}
(tmp / "w" / "t.json").parent.mkdir(exist_ok=True)
tr2 = start_after_clap(tr, tmp / "w" / "t.json", main, True, tmp / "w", log=lambda *a, **k: None)
assert tr2["clap"] == 25.0 and tr2["words"][0]["s"] >= 25.25 and tr2["sentences"][0]["text"].startswith("So")
norm = moments.normalize({"clips": [{"start_sentence": 0, "end_sentence": 0}]}, tr2)
assert norm["clips"][0]["start"] >= 25.25
print(f"clap: at {t:.2f}s (strength {strength:.0f}); clips start after it")

# 4. Take One's own cue markers become chapters when there's no filming-viewer log
cam = tmp / "own" / "camera.mov"
cam.parent.mkdir()
cam.write_bytes(b"")
(cam.parent / "take.json").write_text(json.dumps({"markers": [
    {"kind": "note", "time": 1.0, "title": "Cold open"}, {"kind": "note", "time": 40.0, "title": "Why"},
    {"kind": "good", "time": 50.0}, {"kind": "note", "time": 90.0, "title": "Pitch an App"}]}))
sents = [{"id": i, "s": i * 10.0 + 0.5, "e": i * 10.0 + 9} for i in range(12)]
assert cues.take_chapters(cam, sents) == [[0, "Cold open"], [4, "Why"], [9, "Pitch an App"]]
print("chapters: from Take One's Next cue markers")

# 4b. Episode 1 logs part a and part b in one cue file: each phone video gets its own part
import datetime as dt  # noqa: E402
ms = lambda iso: int(dt.datetime.fromisoformat(iso).timestamp() * 1000)  # noqa: E731
doc = {"takes": [{"part": "a", "clapAt": ms("2026-12-09T16:31:05+00:00")},
                 {"part": "b", "clapAt": ms("2026-12-09T18:40:00+00:00")}]}
assert cues.pick_take(doc, video=main)["part"] == "a"
assert cues.pick_take(doc)["part"] == "b"
print("two parts: the cue log's part a goes with the part-a video")

# 5. markers.csv with the new name column (older takes without it still read)
(tmp / "csv").mkdir()
(tmp / "csv" / "markers.csv").write_text('timecode,seconds,type,name\n00:00:01:00,1.000,Marker,"Why, really"\n'
                                         '00:00:02:00,2.000,Good bit,""\n')
ms = read_markers(tmp / "csv" / "markers.csv")
assert ms[0]["label"] == "Why, really" and ms[1]["kind"] == "good"
print("markers.csv: cue names read")

# 6. clip titles read as whole thoughts
S = [{"text": "And so I went to the school to take these classes."},
     {"text": "Nobody tells you this, but it changed everything."}]
assert moments.short_title(S).startswith("Nobody tells you this"), moments.short_title(S)
assert not moments.short_title([{"text": "My wife even took him to the school to take these classes."}]).endswith(" the")
print("titles: ok")

# 7. two cameras in the full episode: B comes in after a while on A, only where B was rolling, never last
shots = [{"s": 0, "e": 8, "frame": "wide"}, {"s": 8, "e": 16, "frame": "medium"},
         {"s": 16, "e": 24, "frame": "tight"}, {"s": 24, "e": 32, "frame": "medium"},
         {"s": 32, "e": 40, "frame": "wide"}]             # the last thought stays on the main camera
n = episode.assign_cameras(shots, -10.0, 100.0)          # B started 10 s late: not rolling at 8 s
assert n == 1 and shots[1]["cam"] == "a" and shots[3]["cam"] == "b" and shots[3]["frame"] == "wide" and shots[4]["cam"] == "a"
print("two cameras: ok")

# 8. the journey pack is found from the episode folder, however deep the take is
(ep / "Journey").mkdir()
(ep / "Journey" / "journey.json").write_text("{}")
assert journey.find_pack(main, ep / "Clips" / take.name, {}) == (ep / "Journey" / "journey.json").resolve()
assert journey.find_pack(take / "camera.mov", take / "Clips", {}) == (ep / "Journey" / "journey.json").resolve()
print("journey pack: found from Raw/<take>")

# 9. Episode 1 in two parts: joined into one, with subtitles and chapters moved along
from clipengine import join as joiner  # noqa: E402
parts = []
for k, (secs, chap) in enumerate(((6, "0:00 Cold open\n0:03 Why"), (4, "0:00 The reveal"))):
    d = ep / "Clips" / f"part{k}"
    d.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=gray:s=320x180:r=30:d={secs}",
                    "-f", "lavfi", "-i", f"sine=d={secs}:sample_rate=48000", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-ar", "48000", "-shortest", str(d / "episode.mp4")], check=True)
    (d / "episode.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nhello\n")
    (d / "episode-chapters.txt").write_text(chap + "\n")
    parts.append(d)
info = joiner.join(parts, ep / "Clips" / "joined")
assert abs(info["length"] - 10) < 0.3, info
assert info["chapters"] == ["0:00 Cold open", "0:03 Why", "0:06 The reveal"], info
assert "00:00:07,0" in (ep / "Clips" / "joined" / "episode.srt").read_text()
print("two parts: joined, chapters and subtitles shifted")
print("pipeline selftest ok")
