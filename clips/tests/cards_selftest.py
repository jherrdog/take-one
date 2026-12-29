"""Self-test: title cards never crash on what a plan can hold (found by the full pipeline test 2026-12-18:
a one-line title_lines crashed the cold open)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import episode  # noqa: E402

for t in (["One line only"], ["A", "B", "C"], ["Two", "lines here"], "Single", "", "Plain title text", []):
    assert "Dialogue" in episode.card_ass("title", t, 4.0), t
_a = episode.flush_left("""Style: Name,Anton,86,a,b,c,d,0,0,0,0,100,100,2,0,3,16,0,7,0,0,0,1
Style: Role,Oswald,46,a,b,c,d,1,0,0,0,100,100,3,0,3,10,0,7,0,0,0,1
Dialogue: 2,0:00:02.50,0:00:08.50,Name,,0,0,0,,{\\move(-420,790,%d,790,0,260)}A
Dialogue: 2,0:00:02.65,0:00:08.50,Role,,0,0,0,,{\\move(-420,915,%d,915,0,260)}B""" % (episode.GX, episode.GX))
assert f"-420,790,{episode.GX},790" in _a and f"-420,915,{episode.GX - 6},915" in _a, _a      # both boxes start at GX - 16
print("cards selftest ok")
from clipengine.brand import badge_overlay  # noqa: E402
_r = episode.room_times([{"s": 0, "e": 2.0}, {"s": 5.0, "e": 6.5, "room": True}, {"s": 9.0, "e": 10.0}])
assert _r == [(2.0, 3.5)], _r
assert "enable" in badge_overlay("a", "1:v", "b", 99, "0", "0", 1.0, hide=_r) and "enable" not in badge_overlay("a", "1:v", "b", 99, "0", "0", 1.0)
# the last look sinks to black before the end card: a second when there's room, never over the last word
from clipengine import episode as _ep
assert _ep.sink(60.0, [{"e": 56.0}]) == "fade=t=out:st=59.000:d=1.000"
assert _ep.sink(60.0, [{"e": 59.1}]) == "fade=t=out:st=59.300:d=0.700"
assert _ep.sink(60.0, [{"e": 59.9}]).endswith("d=0.500")

print("the badge steps aside for a shot of the room: ok")
# the end card in the show's colours turned around: light letters on the dark one; the address bar keeps its own
from clipengine.brand import ass_color as _ac, CREAM as _c, BLACK as _b
_st = lambda dark: {l.split(",")[0][7:]: l.split(",")[3] for l in episode.card_ass("outro", "x", 8.0, dark).splitlines() if l.startswith("Style:")}
assert _st(False)["Mid"] == _st(False)["Url"] == _ac(_b) and _st(True)["Mid"] == _st(True)["Url"] == _ac(_c)
assert _st(True)["Bar"] == _st(False)["Bar"] == _ac(_c)
print("dark end card: ok")
from clipengine import coldopen as _co
assert _co.card_ass_title(["A", "b c"], 2.0, True) != _co.card_ass_title(["A", "b c"], 2.0) == episode.card_ass("title", ["A", "b c"], 2.0)
# a title card never opens empty: its first line is there from the first frame, the rest within an eighth of a second
_starts = [l.split(",")[1] for l in episode.card_ass("title", ["A", "b c"], 2.0).splitlines() if l.startswith("Dialogue")]
assert _starts[1] == "0:00:00.00" and max(_starts) <= "0:00:00.13", _starts
