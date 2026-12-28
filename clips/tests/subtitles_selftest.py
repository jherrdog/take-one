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
# a word held back for effect lands on its own, and never shares a subtitle with the next sentence
held = said("How long should I") + said("wait? What are the things that I should try next?", 4.0)
got = [" ".join(w["w"] for w in c) for c in episode.sub_cues(held)]
assert got[:2] == ["How long should I", "wait?"], got
print(f"subtitles selftest ok ({len(cues)} cues)")

# a word the cut only trimmed is still heard, so it's still written; one mostly cut away is not
from clipengine.episode import heard_words  # noqa: E402
_w = [{"w": "And", "s": 1.0, "e": 1.5}, {"w": "so.", "s": 1.5, "e": 2.0}, {"w": "Gone", "s": 2.0, "e": 2.5}]
_h = heard_words(_w, [{"s": 1.2, "e": 2.1}], lambda t: t - 1.2)
assert [w["w"] for w in _h] == ["And", "so."] and abs(_h[0]["s"]) < 1e-6, _h
print("heard words: ok")
