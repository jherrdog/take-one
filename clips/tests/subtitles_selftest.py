"""Self-test: the episode's subtitles read like subtitles: no lone last word, no overlaps, whole phrases, two lines
at most, and the cold open has them too."""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import episode  # noqa: E402


def said(text, t=0.0, per=0.28, pause=0.5):
    out = []
    for w in text.split():
        out.append({"w": w, "s": round(t, 3), "e": round(t + per - 0.02, 3)})
        t += per + (pause if re.search(r"[.?!]$", w) else 0)
    return out


talk = said("I basically took two weeks and built it out. And the amazing thing is that I work at a school full-time. "
            "Yes. What are the things that I really should focus on? We wanted to make a beautiful garden, and we wanted "
            "it to be a place where the whole street could come and sit down together in the evening.")
opening = said("It took us two weeks. We were not sure it would work.", 0.2)
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "e.srt"
    episode.srt(talk, p, 10.0, opening)
    cues = [b.split("\n") for b in p.read_text().strip().split("\n\n")]


def sec(t):
    h, m, s = t.replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


times = [tuple(map(sec, c[1].split(" --> "))) for c in cues]
assert all(b[0] >= a[1] for a, b in zip(times, times[1:])), "no two subtitles at once"
assert all(e > s for s, e in times)
assert times[0][0] < 1 and any(s >= 10 for s, _ in times), "the cold open is subtitled, and the talk starts after it"
for c in cues:
    assert len(c) <= 4 and all(len(ln) <= episode.SUB_LINE for ln in c[2:]), c
    text = " ".join(c[2:])
    assert len(text.split()) > 1 or text == "Yes.", ("a word left on its own", text)
    assert text.split()[-1].lower() not in {"a", "the", "and", "to", "of", "i"}, ("ends on a dangling word", text)
assert " ".join(" ".join(c[2:]) for c in cues) == " ".join(w["w"] for w in opening + talk), "every word, in order"
# two lines of the opening, taken from different places in the talk, never share a subtitle
_two = [{**w, "bite": 0} for w in said("We open the garden this week,", 0.1)] + [{**w, "bite": 1} for w in said("I was not sure.", 1.7)]
with tempfile.TemporaryDirectory() as d:
    episode.srt(talk, Path(d) / "e.srt", 10.0, _two)
    _c = [" ".join(b.split("\n")[2:]) for b in (Path(d) / "e.srt").read_text().strip().split("\n\n")]
assert _c[:2] == ["We open the garden this week.", "I was not sure."], _c[:2]
# a word held back for effect lands on its own, and never shares a subtitle with the next sentence
held = said("How long should I") + said("wait? What are the things that I should try next?", 4.0)
got = [" ".join(w["w"] for w in c) for c in episode.sub_cues(held)]
assert got[:2] == ["How long should I", "wait?"], got
# a small last word after a long pause stays with its line: "it." alone on the screen reads as a mistake
_it = said("I can not even believe") + said("it.", 4.0)
assert [" ".join(w["w"] for w in c) for c in episode.sub_cues(_it)] == ["I can not even believe it."]
print(f"subtitles selftest ok ({len(cues)} cues)")

# a word the cut only trimmed is still heard, so it's still written; one mostly cut away is not
from clipengine.episode import heard_words  # noqa: E402
_w = [{"w": "And", "s": 1.0, "e": 1.5}, {"w": "so.", "s": 1.5, "e": 2.0}, {"w": "Gone", "s": 2.0, "e": 2.5}]
_h = heard_words(_w, [{"s": 1.2, "e": 2.1}], lambda t: t - 1.2)
assert [w["w"] for w in _h] == ["And", "so."] and abs(_h[0]["s"]) < 1e-6, _h
print("heard words: ok")
# the opening's captions never overlap, even when a line's first word is timed a hair before its own shot
from clipengine import coldopen  # noqa: E402
_w = said("We open the garden this week.", 5.0)
_v = said("It was not easy at all.", 9.0)
_b = [{"start": 5.0, "end": _w[-1]["e"], "calm": True}, {"start": 9.008, "end": _v[-1]["e"] + 0.3, "calm": True}]
_len = _b[0]["end"] - _b[0]["start"]
_a = [ln.split(",")[1:3] for ln in coldopen.letterbox_ass(12.0, [(0.0, _b[0]), (_len - 0.012, _b[1])], _w + _v, 11.0).splitlines()
      if ln.startswith("Dialogue") and ",Cap," in ln]
assert len(_a) >= 2 and all(b[0] >= a[1] for a, b in zip(_a, _a[1:])), _a
print("opening captions and subtitles: ok")
# the host's name comes up as they say it, and leaves soon after
assert episode.name_tag_at("Sam Lee", said("Hello there, I'm Sam Lee.", 1.0))[0] < 3
_n = said("I am Sam and this is my garden.", 6.0)
assert abs(episode.name_tag_at("Sam Lee", _n)[0] - (_n[2]["s"] - 0.1)) < 0.01
assert episode.name_tag_at("Sam Lee", said("Welcome back to the garden.", 0.0)) == (2.5, 2.5 + episode.NAME_TAG)
print("name tag: ok")
_w = [{"w": x, "s": float(i), "e": i + 0.9} for i, x in enumerate("Teach me and tell me. How should I pause?".split())]
_h = heard_words(_w, [{"s": 0.0, "e": 2.0}, {"s": 5.0, "e": 9.0}], lambda t: t)
assert " ".join(w["w"] for w in _h) == "Teach me. How should I pause?", _h
print("half a sentence left out never runs on into the next: ok")

from clipengine.coldopen import resolve_bites  # noqa: E402
_t = {"words": [{"w": "We", "s": 1.0, "e": 1.3}, {"w": "made", "s": 1.3, "e": 1.6}, {"w": "it.", "s": 1.6, "e": 2.0},
                {"w": "I", "s": 2.14, "e": 2.5}, {"w": "know.", "s": 2.5, "e": 3.0}],
      "sentences": [{"id": 0, "s": 1.0, "e": 2.0, "w0": 0, "w1": 2}, {"id": 1, "s": 2.14, "e": 3.0, "w0": 3, "w1": 4}]}
assert 2.0 <= resolve_bites([{"s": 0, "tail": 0.7}], _t)[0]["end"] < 2.14, "the opening ran into the next word"
assert abs(resolve_bites([{"s": 1, "tail": 0.7}], _t)[0]["end"] - 3.7) < 0.01, "a tail with nothing after it was cut"
print("an opening line's tail never runs into the next word: ok")
