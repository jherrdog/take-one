"""Story thumbnail: the plan's words become one idea (3 words max) or a problem/answer split, it renders,
measures itself, and its checks catch too many words, small letters and a missing face."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import thumbnail as th  # noqa: E402

assert th.spec_for("Heretic?") == {"words": ["Heretic?"]}
assert th.spec_for(["One week", "later"]) == {"words": ["One", "week", "later"]}
assert th.spec_for({"problem": "Day 1", "answer": "Day 171"}) == {"problem": "Day 1", "answer": "Day 171"}
assert th.word_count(th.spec_for({"problem": "Day 1", "answer": "Day 171"})) == 4
print("words: ok")

from scratch import scratch  # noqa: E402
tmp = Path(scratch())
vid = tmp / "v.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=12",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(vid)], check=True)
m1 = th.render_story(vid, {"smile": (5.0, None)}, th.spec_for("Heretic?"), tmp / "a.png")
m2 = th.render_story(vid, {"smile": (5.0, None), "serious": (8.0, None)},
                     th.spec_for({"problem": "Stuck", "answer": "Shipped"}), tmp / "b.png")
m3 = th.render_story(vid, {"smile": (5.0, None)}, th.spec_for("I built an app last night for all of us"), tmp / "c.png")
assert (tmp / "a.png").exists() and json.loads((tmp / "a.json").read_text())["words"] == 1
names = lambda m: {c["name"]: c["ok"] for c in th.check(m)}  # noqa: E731
assert names(m1)["Thumbnail: 3 words or fewer"] and names(m1)["Thumbnail: words big enough for a phone"], m1
assert names(m2)["Thumbnail: words big enough for a phone"] and m2["layout"] == "split", m2
assert not names(m3)["Thumbnail: 3 words or fewer"], m3
assert not names(m1)["Thumbnail: a real face, big"]             # a test pattern has no face
near, far = th.face_place(0.7), th.face_place(0.52)
assert near[1] > far[1] and near[2] > far[2] and th.face_place(3)[0] == th.FACE_CLOSE
print("render + checks: ok")
print("thumbnail selftest ok")

# the fill light: a shadow across the cheek comes up part of the way; lit skin, the background and detail stay
import numpy as _np
from PIL import Image as _I, ImageDraw as _D
from clipengine import thumbnail as _t
_im = _I.new("RGB", (640, 360), (12, 12, 14))
_d = _D.Draw(_im)
_d.ellipse((220, 40, 420, 320), fill=(205, 165, 140))
_d.ellipse((345, 180, 400, 250), fill=(130, 98, 80))                    # the shadow
_d.line((260, 220, 300, 220), fill=(150, 115, 95), width=1)             # a line on the lit side
_box = (220 / 640, 40 / 360, 200 / 640, 280 / 360)
_o = _t.fill_light(_im, _box)
_g = lambda im, x, y: _np.asarray(im)[y - 3:y + 4, x - 3:x + 4].mean()
assert _g(_o, 372, 215) > _g(_im, 372, 215) * 1.1, (_g(_im, 372, 215), _g(_o, 372, 215))
assert _g(_o, 372, 215) < _g(_im, 280, 180) * 0.95                       # still a shadow, not flat
assert abs(_g(_o, 280, 180) - _g(_im, 280, 180)) < 3 and abs(_g(_o, 60, 60) - _g(_im, 60, 60)) < 0.5
assert _o.getpixel((280, 220))[0] < _o.getpixel((280, 205))[0] - 35      # the line is still there
assert _t.fill_light(_im, _box, 0) is _im and _t.fill_light(_im, None) is _im
print("fill light: ok")
