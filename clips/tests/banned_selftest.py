"""Banned words (studio.json "banned_words"): found in any form, flagged at planning, and the post step
refuses an approved item whose words carry one, even if they were typed on the approval page."""
import json
import os
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parents[1]
from scratch import scratch  # noqa: E402
tmp = Path(scratch())
(tmp / "studio.json").write_text(json.dumps({"name": "Test Show", "banned_words": ["woke"]}))
env = {**os.environ, "CLIPENGINE_STUDIO": str(tmp / "studio.json"), "PYTHONPATH": str(here)}

r = subprocess.run([sys.executable, "-c", "from clipengine.quality import banned_hits as b; "
                    "print(b('That was WOKE'), b('#WokeWarrior'), b('a calm, kind word'))"],
                   env=env, cwd=here, capture_output=True, text=True)
assert r.stdout.strip() == "['woke'] ['woke'] []", r.stdout + r.stderr
print("found in any case, inside a hashtag, and not in clean words: ok")

ep = tmp / "Episode 1"
(ep / "Publish").mkdir(parents=True)
clip = ep / "Publish" / "c.mp4"
clip.write_bytes(b"x")
items = {"clip1.shorts": {"clip": 1, "platform": "shorts", "file": str(clip), "title": "Fine", "text": "so woke"},
         "clip1.x": {"clip": 1, "platform": "x", "file": str(clip), "title": "Fine", "text": "all good"}}
(ep / "Publish" / "approval.json").write_text(json.dumps({"items": items, "posted": {}}))
r = subprocess.run([sys.executable, "-m", "clipengine.post", str(ep), "--dry-run"], env=env, cwd=here,
                   capture_output=True, text=True, stdin=subprocess.DEVNULL)
out = r.stdout + r.stderr
assert "NOT posting clip1.shorts" in out and "would post: clip1.x" in out, out
assert json.loads((ep / "Publish" / "approval.json").read_text())["posted"] == {}
print("post step refuses the item with the word, keeps the clean one: ok")
print("banned selftest ok")
