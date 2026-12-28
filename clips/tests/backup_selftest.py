"""Backup on a made-up studio folder: copies settings + episodes, only changes the second time, never
deletes, skips keys and locks, remembers the drive, --auto waits 20 h, and the time the health check reads is written."""
import os
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parents[1]
from scratch import scratch  # noqa: E402
home = Path(scratch())
ws, drive = home / "Take One Studio", home / "Drive"
(ws / "Settings").mkdir(parents=True)
(ws / "Settings" / "studio.json").write_text("{}")
raw = ws / "Episodes" / "Episode 1" / "Raw"
raw.mkdir(parents=True)
(raw / "CamA.mov").write_bytes(b"x" * 1000)
(ws / "Episodes" / "Episode 1" / ".run.lock").write_text("1")
(home / ".config" / "take-one-studio").mkdir(parents=True)
(home / ".config" / "take-one-studio" / "upload-post.key").write_text("secret")
drive.mkdir()
env = {**os.environ, "HOME": str(home), "TOS_WORKSPACE": str(ws), "PYTHONPATH": str(here)}
env.pop("CLIPENGINE_STUDIO", None)
run = lambda *a: subprocess.run([sys.executable, "-m", "clipengine.backup", *a], env=env, cwd=here,  # noqa: E731
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)

r = run()
assert r.returncode == 2 and "--to" in r.stdout, r.stdout
r = run("--to", str(drive))
assert r.returncode == 0 and "2 new or changed" in r.stdout, r.stdout + r.stderr
b = drive / "Take One Studio Backup"
assert (b / "Episodes" / "Episode 1" / "Raw" / "CamA.mov").read_bytes() == b"x" * 1000
assert not (b / "Episodes" / "Episode 1" / ".run.lock").exists() and not list(b.rglob("*.key"))
(raw / "CamA.mov").unlink()
(ws / "Settings" / "studio.json").write_text('{"name": "x"}')
r = run()
assert "1 new or changed" in r.stdout and (b / "Episodes" / "Episode 1" / "Raw" / "CamA.mov").exists(), r.stdout
r = run("--auto")
assert r.returncode == 0 and not r.stdout, r.stdout        # backed up minutes ago: nothing to do
r = subprocess.run([sys.executable, "-c", "from clipengine import backup; import time; "   # what the health check reads
                    "print(time.time() - backup.last() < 3600)"], env=env, cwd=here, capture_output=True, text=True)
assert r.stdout.strip() == "True", r.stdout + r.stderr
print("backup selftest ok")
