"""Finished videos to the team's drive: follows the drive by its name, copies only finished episodes and only
what changed, never deletes, waits (no error) when the drive is unplugged, and --auto copies what waited."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

here = Path(__file__).resolve().parents[1]
from scratch import scratch  # noqa: E402
home = Path(scratch())
ws, vols = home / "Take One Studio", home / "Volumes"
(ws / "Settings").mkdir(parents=True)
(ws / "Settings" / "studio.json").write_text(json.dumps({"show": "Test Show", "show_folder": str(ws / "Episodes")}))
ep = ws / "Episodes" / "Episode 1 - Test"
for d in ("Raw", "Clips", "Episode", "Publish"):
    (ep / d).mkdir(parents=True)
(ep / "Raw" / "CamA.mov").write_bytes(b"r" * 5000)
(ep / "Episode" / "episode.mp4").write_bytes(b"e" * 3000)
(ep / "Episode" / "thumbnail.png").write_bytes(b"t" * 100)
(ep / "Clips" / "clip-01-a.mp4").write_bytes(b"c" * 800)
(ep / "Clips" / "transcript.json").write_text("{}")
(ep / "Clips" / ".work" / "episode").mkdir(parents=True)
(ep / "Clips" / ".work" / "episode" / "seg.mov").write_bytes(b"w" * 2000)
(ep / "Clips" / ".work" / "CamA-sdr.mov").write_bytes(b"s" * 900)       # HDR camera's tone-mapped copy
(ep / "Clips" / "clips.json").write_text(json.dumps({"source": str(ep / "Clips" / ".work" / "CamA-sdr.mov")}))
(ep / "Publish" / "audio").mkdir()
(ep / "Publish" / "audio" / "ep.mp3").write_bytes(b"m" * 400)
(ep / "run-status.json").write_text(json.dumps({"state": "running"}))
vols.mkdir()
env = {**os.environ, "HOME": str(home), "TOS_WORKSPACE": str(ws), "PYTHONPATH": str(here),
       "CLIPENGINE_TEST_VOLUMES": str(vols), "CLIPENGINE_NO_NOTIFY": "1",
       "CLIPENGINE_STUDIO": str(ws / "Settings" / "studio.json")}
run = lambda *a: subprocess.run([sys.executable, "-m", "clipengine.deliver", *a], env=env, cwd=here,  # noqa: E731
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)

(vols / "Studio SSD").mkdir()
r = run("--to", str(vols / "Studio SSD" / "Finished videos"))
assert r.returncode == 0 and '"Studio SSD"' in r.stdout, r.stdout + r.stderr
conf = json.loads((home / ".config" / "take-one-studio" / "deliver-to.json").read_text())
assert conf == {"drive": "Studio SSD", "folder": "Finished videos"}, conf
print("a place on a drive is remembered by the drive's name: ok")

r = run("--auto")
out = vols / "Studio SSD" / "Finished videos" / "Test Show" / ep.name
assert r.returncode == 0 and not out.exists(), "copied an episode that isn't finished"
assert (ep / "Clips" / ".work" / "episode" / "seg.mov").exists(), "scratch cleared before the episode was finished"
print("an unfinished episode is never copied, and its scratch stays: ok")

(ep / "run-status.json").write_text(json.dumps({"state": "ready"}))
r = run("--auto")
assert r.returncode == 0, r.stdout + r.stderr
got = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())
assert got == ["Clips/clip-01-a.mp4", "Episode/episode.mp4", "Episode/thumbnail.png", "Publish/audio/ep.mp3"], got
print("finished episode copied: the episode, shorts, thumbnail and podcast (no raw files, no transcript): ok")
assert not (ep / "Clips" / ".work" / "episode").exists() and (ep / "Raw" / "CamA.mov").exists(), "scratch not cleared after delivery"
assert (ep / "Clips" / ".work" / "CamA-sdr.mov").exists(), "removed the camera copy the edit is made from"
assert (ep / "Clips" / "transcript.json").exists()
print("once on the drive, the in-between renders are cleared (raw, finished files and the edit's camera copy kept): ok")

r = run("--auto")
assert "Copied" not in r.stdout, r.stdout
print("nothing changed, nothing copied again: ok")

(out / "Episode" / "my-note.txt").write_text("keep me")
(ep / "Clips" / "clip-01-a.mp4").unlink()
time.sleep(1.1)
(ep / "Episode" / "episode.mp4").write_bytes(b"E" * 3100)
r = run("--auto")
assert "Copied 1 " in r.stdout, r.stdout + r.stderr
assert (out / "Episode" / "my-note.txt").exists() and (out / "Clips" / "clip-01-a.mp4").exists()
assert (out / "Episode" / "episode.mp4").stat().st_size == 3100
print("a re-made episode copies only what changed, and nothing on the drive is deleted: ok")

(vols / "Studio SSD").rename(vols / "unplugged")
time.sleep(1.1)
(ep / "Episode" / "episode.mp4").write_bytes(b"F" * 3200)
r = run(str(ep))
assert r.returncode == 2 and "isn't plugged in" in r.stdout, r.stdout + r.stderr
r = run("--status")
assert "not plugged in" in r.stdout and ep.name in r.stdout, r.stdout
print("drive unplugged: no error, the episode waits and --status says so: ok")

(vols / "unplugged").rename(vols / "Studio SSD")
r = run("--auto")
assert "Copied 1 " in r.stdout and (out / "Episode" / "episode.mp4").stat().st_size == 3200, r.stdout
print("drive plugged back in: the waiting episode is copied by the background helper: ok")

other = home / "Another Show" / "Pilot"
for d in ("Raw", "Episode"):
    (other / d).mkdir(parents=True)
(other / "Episode" / "episode.mp4").write_bytes(b"p" * 50)
(other / "run-status.json").write_text(json.dumps({"state": "ready"}))
(ws / "Settings" / "studio.json").write_text(json.dumps({"show": "Test Show", "show_folder": str(home / "Main Show")}))
(home / "Main Show").mkdir()
r = run("--auto")
assert (vols / "Studio SSD" / "Finished videos" / "Another Show" / "Pilot" / "Episode" / "episode.mp4").exists(), r.stdout + r.stderr
print("a second show kept beside the first goes to its own folder on the drive: ok")
scratch = home / "Scratch ep"
(scratch / "Clips" / ".work").mkdir(parents=True)
(scratch / "Clips" / ".work" / "CamA-sdr.mov").write_bytes(b"c" * 10)
(scratch / "run-status.json").write_text(json.dumps({"state": "ready"}))
(scratch / "Clips" / "clips.json").write_text("{not json")
r = subprocess.run([sys.executable, "-c", "import sys; from pathlib import Path; from clipengine.deliver import clear_scratch; "
                    "print(clear_scratch(Path(sys.argv[1])))", str(scratch)], cwd=here, capture_output=True, text=True)
assert r.stdout.strip() == "0" and (scratch / "Clips" / ".work" / "CamA-sdr.mov").exists(), r.stdout + r.stderr
print("an unreadable clips.json keeps every camera copy (nothing cleared): ok")
print("ALL OK")
