"""Self-test: the problem report has what support needs and never a key, a video or a transcript.

    python tests/report_selftest.py
"""
import json, os, sys, tempfile, zipfile
from pathlib import Path

from scratch import scratch  # noqa: E402
home = Path(scratch())
os.environ["HOME"] = str(home)
os.environ.pop("CLIPENGINE_STUDIO", None)
ws = home / "Take One Studio"
(ws / "Settings").mkdir(parents=True)
(ws / "Settings" / "studio.json").write_text(json.dumps({"show": "Test Show", "show_folder": str(ws / "Episodes")}))
key = "upk_9f8a7b6c5d4e3f2a1b0c9d8e7f6a5b4c"
data = home / ".config" / "take-one-studio"
data.mkdir(parents=True)
(data / "upload-post.key").write_text(key + "\n")
(data / "history.log").write_text("2026-12-18 10:00:00  now using abc123 (was nothing)\n")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import report  # noqa: E402

ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


ep = ws / "Episodes" / "Episode 4 - Broken"
for d in ("Raw", "Clips", "Publish"):
    (ep / d).mkdir(parents=True)
(ep / "Raw" / "CamA.mov").write_bytes(b"\0" * 1000)
(ep / "Clips" / "transcript.txt").write_text("S0001 [00:00-00:04] a private sentence from the recording")
(ep / "run-status.json").write_text(json.dumps({"state": "failed", "step": "full episode", "error": "The disk is full.",
                                                "error_fix": "Free up space", "error_kind": "disk",
                                                "steps": {"full episode": {"ok": False, "minutes": 3.2}}}))
(ep / "run.log").write_text(f"posting with Authorization: Apikey {key}\nENOSPC: No space left on device at {home}/x\n")
z = report.make(ws / "Reports", online=False)
check("the report is a zip in the studio's Reports folder", z.exists() and z.parent == ws / "Reports")
with zipfile.ZipFile(z) as f:
    names = f.namelist()
    allt = "\n".join(f.read(n).decode() for n in names)
summary = next(n for n in names if n.endswith("report.md"))
check("summary says what happened and the fix", "The disk is full." in allt and "Free up space" in allt)
check("health check included", any(n.endswith("health.json") for n in names))
check("run.log and raw file list included", any("run.log" in n for n in names) and any("raw files" in n for n in names))
check("update history included", "now using abc123" in allt)
check("the posting key never appears", key not in allt and "9f8a7b6c5d4e" not in allt)
check("no transcript words", "private sentence" not in allt)
check("no media files", not any(n.lower().endswith((".mov", ".mp4", ".wav", ".png", ".jpg")) for n in names))
check("home folder shortened to ~", str(home) not in allt)
# The health check says when the newest version failed to set up here (until something switches in).
from clipengine.doctor import last_update_failure
hist = home / "upd"
hist.mkdir()
check("no history: nothing to report", last_update_failure(hist) == "")
(hist / "history.log").write_text("2026-12-20 10:00:00  now using aaa (was nothing)\n"
                                  "2026-12-27 09:00:00  update to bbb: self-test failed\n")
check("a failed update is reported", "bbb failed its self-test" in last_update_failure(hist))
with (hist / "history.log").open("a") as f:
    f.write("2026-12-28 09:00:00  now using ccc (was aaa)\n")
check("a later switch clears it", last_update_failure(hist) == "")
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
