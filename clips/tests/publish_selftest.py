"""Publish kit on a tiny made-up episode: audio master loudness, chapters, clip copies, checks."""
import os
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import publish  # noqa: E402

from scratch import scratch  # noqa: E402
root = Path(os.environ.get("PUBLISH_TEST_DIR") or scratch()) / "Episode 9"
(root / "Raw").mkdir(parents=True)
(root / "Episode").mkdir()
take = root / "Clips" / "take1"
take.mkdir(parents=True)
ff = lambda *a: subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)  # noqa: E731
tone = "sine=f=220:d=20,volume=0.3,apulsator=hz=1.3"
ff("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=20", "-f", "lavfi", "-i", tone, "-c:v", "libx264",
   "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-ar", "48000", "-shortest",
   str(root / "Episode" / "Test Episode.mp4"))
(root / "Episode" / "episode-chapters.txt").write_text("0:00 Cold open\n0:08 The build\n")
ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=6", "-f", "lavfi", "-i", "sine=f=330:d=6,volume=0.05",
   "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "1", "-shortest",
   str(take / "clip-01-test.mp4"))
(take / "clips.json").write_text(json.dumps({"clips": [{"title": "Test clip", "file": "clip-01-test.mp4",
    "length": 6, "start": 3, "caption": "A caption that is here.", "hashtags": ["#faith", "#ai"]}]}))
plan = {"title": "Test Episode", "episode": 9, "description": "Words.", "show_notes": "Notes.",
        "platforms": list(publish.PLATFORMS)}
kit = publish.build(root, plan, log=lambda *a: None)
a = kit["audio"]
assert abs(a["lufs"] + 16) <= 1.0 and a["true_peak"] <= -0.9, a
ch = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", a["file"]],
                    capture_output=True, text=True).stdout
assert len(json.loads(ch)["chapters"]) == 2, ch
c = kit["clips"][0]
assert c["qa"]["channels"] == 2 and abs(c["qa"]["lufs"] + 14) <= 1.0, c["qa"]
assert set(c["posts"]) == {p for p in publish.PLATFORMS if publish.PLATFORMS[p]["kind"] == "clip"}
assert all(len(post["text"]) <= publish.PLATFORMS[p]["text_max"] for p, post in c["posts"].items())
assert len(c["posts"]["x"]["text"]) <= 280 and "#Shorts" in c["posts"]["shorts"]["text"]
from clipengine import post as poster   # every platform has a posting form
for p in c["posts"]:
    plats, text, files = poster.form_for(f"clip1.{p}", {"platform": p, "file": c["file"], "text": "t"}, {}, False)
    assert plats and files, p
assert not kit["episode_posts"]["youtube"]["issues"], kit["episode_posts"]["youtube"]
assert (root / "Publish" / "APPROVE AND POST.md").exists()
print("publish selftest ok:", [(x["name"], x["ok"]) for x in kit["checks"] if not x["ok"]])
