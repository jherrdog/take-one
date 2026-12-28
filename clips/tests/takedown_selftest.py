"""Take-down on a made-up posted episode, with a fake curl: preview changes nothing, --yes calls the right
Upload-Post endpoints (cancel a scheduled post, unpublish YouTube), leaves TikTok to a person, and records it."""
import json
import os
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parents[1]
from scratch import scratch  # noqa: E402
tmp = Path(scratch())
ep = tmp / "Episode 9"
(ep / "Publish").mkdir(parents=True)
appr = {"items": {}, "posted": {
    "clip1.youtube": {"links": {"youtube": "https://youtube.com/shorts/abcDEF12345"},
                      "results": {"youtube": {"url": "https://youtube.com/shorts/abcDEF12345", "success": True}}},
    "clip1.tiktok": {"results": {"tiktok": {"url": "https://tiktok.com/@x/video/1", "success": True}}},
    "clip2.x": {"job_id": "job-42", "scheduled_for": "2999-01-01T09:00:00", "platforms": ["x"]}}}
(ep / "Publish" / "approval.json").write_text(json.dumps(appr))
bin_ = tmp / "bin"
bin_.mkdir()
calls = tmp / "calls.txt"
(bin_ / "curl").write_text(f'#!/bin/sh\necho "$@" >> {calls}\ncat >> {calls} 2>/dev/null\necho >> {calls}\n'
                           'echo \'{"success": true}\'\n')
(bin_ / "curl").chmod(0o755)
env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "UPLOAD_POST_API_KEY": "k-test",
       "UPLOAD_POST_USER": "showprofile", "PYTHONPATH": str(here)}
env.pop("CLIPENGINE_STUDIO", None)
run = lambda *a: subprocess.run([sys.executable, "-m", "clipengine.takedown", str(ep), *a], env=env,  # noqa: E731
                                capture_output=True, text=True, cwd=here)

r = run()
assert r.returncode == 0 and "scheduled for 2999" in r.stdout and "live" in r.stdout, r.stdout + r.stderr
r = run("clip1.youtube")
assert "Nothing changed" in r.stdout and not calls.exists(), r.stdout
r = run("clip1.youtube", "--yes")
assert r.returncode == 0, r.stdout + r.stderr
c = calls.read_text()
assert "posts/unpublish" in c and '"post_id": "abcDEF12345"' in c and '"user": "showprofile"' in c, c
r = run("clip2.x", "--yes")
assert r.returncode == 0 and "DELETE" in calls.read_text() and "schedule/job-42" in calls.read_text(), r.stdout
n = calls.read_text().count("Apikey")
r = run("clip1.tiktok", "--yes")
assert "by hand" in r.stdout and "Delete" in r.stdout and calls.read_text().count("Apikey") == n, r.stdout
r = run("clip1.youtube", "--yes")
assert "already taken down" in r.stdout, r.stdout
gone = json.loads((ep / "Publish" / "approval.json").read_text())["taken_down"]
assert set(gone) == {"clip1.youtube", "clip2.x", "clip1.tiktok"}, gone
print("takedown selftest ok")
