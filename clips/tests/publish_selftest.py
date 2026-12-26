"""Publish kit on a tiny made-up episode: audio master loudness, chapters, clip copies, checks."""
import os
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import publish  # noqa: E402

root = Path(os.environ.get("PUBLISH_TEST_DIR") or tempfile.mkdtemp()) / "Episode 9"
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

# platform limits: a clip over a platform's length or file-size cap is flagged before upload, never silently
import tempfile as _tf  # noqa: E402
from clipengine import publish as _pub  # noqa: E402
with _tf.TemporaryDirectory() as _d:
    _big = Path(_d) / "big.mp4"
    with open(_big, "wb") as _fh:
        _fh.truncate(310 * 1000 * 1000)            # sparse: 310 MB on paper, nothing on disk
    _posts = _pub.clip_posts({"length": 150, "path": str(_big), "caption": "c", "title": "t"}, 1, {},
                             ["x", "bluesky", "shorts"], "Ep")["posts"]
    assert any("140s" in i for i in _posts["x"]["issues"]), _posts["x"]
    assert any("MB" in i for i in _posts["bluesky"]["issues"]), _posts["bluesky"]
    assert not any("longer" in i for i in _posts["bluesky"]["issues"] + _posts["shorts"]["issues"])
print("platform limits: ok")

# posting a Short names the one step YouTube offers no API for: its Related video link to the episode
import contextlib as _cl, io as _io  # noqa: E402,E401
from clipengine import post as _post  # noqa: E402
with _tf.TemporaryDirectory() as _d:
    _ep = Path(_d) / "Ep"
    (_ep / "Publish").mkdir(parents=True)
    _clip = _ep / "c1.mp4"
    _clip.write_bytes(b"0")
    (_ep / "Publish" / "approval.json").write_text(json.dumps(
        {"episode_id": "t", "items": {"clip1.shorts": {"platform": "shorts", "file": str(_clip), "text": "hi"}}}))
    os.environ["CLIPENGINE_POST_DRY"] = "1"
    _out = _io.StringIO()
    with _cl.redirect_stdout(_out):
        _post.main([str(_ep)])
    assert "Related video" in _out.getvalue(), _out.getvalue()
print("related video note: ok")
