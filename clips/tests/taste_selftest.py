"""Checks for the show's taste (clipengine.taste): what the Teach page saves really changes the next short."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.pop("CLIPENGINE_TASTE", None)
from clipengine import moments, render, taste  # noqa: E402

T = {"version": 1, "show": "Test", "lessons": [
    {"id": "a", "text": "Leave my pauses in.", "evidence": "3 of 3 picks", "set": {"max_gap": 1.6}},
    {"id": "b", "text": "Let the ending breathe.", "set": {"end_beat": 1.6}},
    {"id": "c", "text": "Never open on a joke."}]}
assert taste.problems(T) == []

# lessons fill in only what the plan left open, and say so
clip = {"title": "x", "end_beat": 0.9}
got = taste.apply(clip, T)
assert got["max_gap"] == 1.6 and got["end_beat"] == 0.9 and got["taste"] == ["Leave my pauses in."], got
assert "taste" not in clip and taste.apply(clip, None) is clip

# broken lessons are named, never quietly used
for bad in ({"version": 2, "lessons": []}, {"version": 1}, [],
            {"version": 1, "lessons": [{"text": ""}]},
            {"version": 1, "lessons": [{"text": "x", "set": {"shell": "rm"}}]},
            {"version": 1, "lessons": [{"text": "x", "set": {"end_beat": 99}}]},
            {"version": 1, "lessons": [{"text": "x", "set": {"end_beat": True}}]},
            {"version": 1, "lessons": [{"text": "x", "set": {"music": "loud"}}]},
            {"version": 1, "lessons": [{"text": "x", "set": {"push": 0}}, {"text": "y", "set": {"push": 0.05}}]}):
    assert taste.problems(bad), bad

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "taste.json"
    os.environ["CLIPENGINE_TASTE"] = str(f)
    assert taste.load() is None and taste.brief() == ""            # no file: a neutral start
    f.write_text("{half a file")
    assert taste.load() is None
    f.write_text(json.dumps(T))
    b = taste.brief()
    assert "Never open on a joke." in b and "[3 of 3 picks]" in b
    # installing keeps one step back
    show, taste.CURRENT.show_folder = taste.CURRENT.show_folder, Path(d) / "Show"
    taste.install(f)
    f.write_text(json.dumps({**T, "lessons": T["lessons"][:1]}))
    dst = taste.install(f)
    assert len(json.loads(dst.read_text())["lessons"]) == 1
    assert len(json.loads((dst.parent / "taste-before.json").read_text())["lessons"]) == 3
    taste.CURRENT.show_folder = show
    # the renderer is handed the lesson
    import clipengine.shorts as shorts
    from types import SimpleNamespace as NS
    seen, real = {}, shorts.render_short
    shorts.render_short = lambda n, plan, *a, **k: seen.update(plan) or dict(plan)
    try:
        src = NS(angle2=None, main=NS(path=Path("a.mp4")), audio=Path("a.mp4"), audio_offset=0.0)
        res = render.render_clip(1, {"title": "t", "start": 0, "end": 5, "quality": False}, src, [], Path(d), Path(d),
                                 log=lambda *_: None)
    finally:
        shorts.render_short = real
    assert seen["max_gap"] == 1.6
    assert res["taste"] == ["Leave my pauses in."]
    del os.environ["CLIPENGINE_TASTE"]
assert moments.brief is taste.brief

# the page and the engine agree on every setting and its limits
page = (ROOT / "clipengine/teach/index.html").read_text()
js = re.search(r"const KNOBS=\{(.*?)\};", page).group(1)
page_knobs = {k: json.loads(re.sub(r"(?<![\d])\.", "0.", v)) for k, v in re.findall(r"(\w+):(\[.*?\])", js)}
assert page_knobs == {k: list(v) for k, v in taste.KNOBS.items()}, page_knobs
print("taste: ok")
