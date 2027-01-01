"""Self-test for the full episode's picture: every shot is finished in one encode and put end to end.

    python tests/episode_selftest.py
Checks, on generated video: the shots match graphics and inserts drawn over the whole edit in one pass, frame by
frame (an insert that runs across a cut, a shot of the room with no badge and the closing fade included); a changed cut never picks up a shot of the earlier one; a new
chapter name only renders the shots it's on; finished parts join without another encode, and say so when they can't.
"""
import contextlib
import io
import os
import sys
from pathlib import Path

os.environ.setdefault("CLIPENGINE_NO_NOTIFY", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import episode as E   # noqa: E402
from clipengine.brand import FONTS_DIR, badge_overlay   # noqa: E402
from clipengine.media import probe, run, together   # noqa: E402
from clipengine.render import _ass_path, concat, join_finished   # noqa: E402

from scratch import scratch   # noqa: E402
tmp = Path(scratch())
FPS, X264 = E.FPS, ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p"]
run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=12", *X264, str(tmp / "cam.mp4")])
run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"mandelbrot=s={E.W}x{E.H}:r=30", "-t", "3", *X264,
     str(tmp / "insert.mp4")])
cam, crop = probe(tmp / "cam.mp4"), (1280, 720, 0, 0)
cuts = [(0.0, 60), (3.02, 45), (5.51, 75), (9.0, 60)]             # (start in the recording, frames)
ROOM, FADE = 2, (7.2, 0.8)                                         # the third shot shows the room; the last look fades
inserts = [{"s": 3.0, "e": 5.2, "file": tmp / "insert.mp4"}]      # over the cut at 3.5 s


def graphics(name):
    return E.graphics_ass({"host": "Sam", "host_role": "Host"}, [], [(0.0, "Start"), (5.6, name)], [], E.CARDS_FROM)


def make(work, cuts, text):
    work.mkdir(exist_ok=True)
    files, jobs, frame = [], [], 0
    for i, (at, nf) in enumerate(cuts):
        f, job = E.shot_job(work, cam, at, crop, frame, nf, text, inserts, badge=i != ROOM, fade_out=FADE)
        jobs += [job] if job else []
        files.append(f)
        frame += nf
    together(jobs)
    return files, len(jobs)


files, made = make(tmp / "w", cuts, graphics("The turn"))
concat(files, tmp / "shots.mp4")
assert made == 4 and not list((tmp / "w").glob("*.part.mp4")), made

# the same edit drawn in one pass over the joined camera shots
plain = []
for i, (at, nf) in enumerate(cuts):
    plain.append(tmp / f"plain{i}.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.4f}", "-i", str(cam.path), "-vf",
         f"fps={FPS}:start_time=0,scale={E.W}:{E.H}:flags=lanczos,setsar=1", "-frames:v", str(nf), *X264, str(plain[-1])])
concat(plain, tmp / "plain.mp4")
(tmp / "g.ass").write_text(graphics("The turn"))
run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp / "plain.mp4"), "-loop", "1", "-i", str(E.BADGE),
     "-itsoffset", "3.0", "-i", str(tmp / "insert.mp4"), "-filter_complex",
     f"[0:v]ass='{_ass_path(tmp / 'g.ass')}':fontsdir='{_ass_path(FONTS_DIR)}'[g0];"
     + badge_overlay("g0", "1:v", "g", E.BADGE_PX, f"W-w-{E.BADGE_XY[0]}", str(E.BADGE_XY[1]), 1.0).replace(
         ":shortest=1", ":shortest=1:enable='lt(t,3.499)+gte(t,5.999)'")
     + ";[g][2:v]overlay=eof_action=pass:enable='between(t,3.0,5.199)',fade=t=out:st=7.2:d=0.8[v]", "-map", "[v]", *X264, str(tmp / "whole.mp4")])
log = tmp / "ssim.txt"
run(["ffmpeg", "-v", "error", "-i", str(tmp / "shots.mp4"), "-i", str(tmp / "whole.mp4"), "-lavfi",
     f"ssim=stats_file={log}", "-f", "null", "-"])
like = [float(ln.split("All:")[1].split()[0]) for ln in log.read_text().splitlines()]
assert len(like) == 240 and min(like) > 0.93, (len(like), min(like), like.index(min(like)))
print(f"every frame matches one pass over the whole edit (240 frames, lowest {min(like):.3f})")

again, made = make(tmp / "w", cuts, graphics("The turn"))
assert again == files and made == 0
renamed, made = make(tmp / "w", cuts, graphics("A new name"))
assert made == 1 and renamed[:3] == files[:3], made               # the card comes in at 6.0 s: the last shot only
moved, made = make(tmp / "w", [cuts[0], (3.5, 45), *cuts[2:]], graphics("The turn"))
assert made == 1 and moved[1] != files[1], made
print("only what changed is rendered again, and an old shot never lands in a new cut")

E.tidy_shots(tmp / "w", moved)
assert files[1].exists()                                          # undoing that change finds its shot still there
os.utime(files[1], (0, 0))
E.tidy_shots(tmp / "w", moved)
assert not files[1].exists() and all(p.exists() for p in moved)
print("a shot no edit uses any more is kept two days, then goes")

say = io.StringIO()
with contextlib.redirect_stdout(say):
    lengths = join_finished(moved[:2] + moved[3:], tmp / "joined.mp4", tmp)
assert not say.getvalue() and abs(sum(lengths) - 5.5) < 0.001 and abs(probe(tmp / "joined.mp4").duration - 5.5) < 0.001
run(["ffmpeg", "-y", "-v", "error", "-i", str(files[0]), "-c:v", "libx264", "-preset", "veryfast", str(tmp / "older.mp4")])
with contextlib.redirect_stdout(say):
    join_finished([tmp / "older.mp4", files[2]], tmp / "mixed.mp4", tmp)
assert "older.mp4 was encoded differently" in say.getvalue() and "still differ" not in say.getvalue() and abs(probe(tmp / "mixed.mp4").duration - 4.5) < 0.05
print("finished parts join as they are; a part from an older version is said out loud")
print("ALL OK")
