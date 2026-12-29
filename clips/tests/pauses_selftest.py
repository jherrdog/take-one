"""Pauses, endings, caption breaks and two-camera colour in the shorts (made-up timings, no footage).

    python3 clips/tests/pauses_selftest.py
"""
import re
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import media, shorts as s  # noqa: E402


def w(t, a, b):
    return {"w": t, "s": a, "e": b}


def main():
    # 1. a long pause keeps more than a short one, and never more than the mood's limit
    kept = []
    for gap in (0.6, 1.5, 4.0):
        words = [w("One.", 0.5, 1.0), w("Two.", 1.0 + gap, 1.5 + gap)]
        segs = s.segments(words, 0.4, 1.6 + gap)
        out = s.breathe(segs, words, s.PAUSE_MAX["tender"])
        kept.append((out[0][1] - 1.0) + (1.0 + gap - out[1][0]))
    assert kept[0] < kept[1] < kept[2] <= s.PAUSE_MAX["tender"] + 0.11, kept
    print("a cut pause follows the real one:", [round(x, 2) for x in kept], "ok")

    # 1b. many pauses together stay under a share of the whole
    many = [w(f"Word{i}.", i * 3.0, i * 3.0 + 0.6) for i in range(8)]
    segs = s.segments(many, 0.0, 21.7)
    out = s.breathe(segs, many, s.PAUSE_MAX["tender"])
    alone = s.breathe(segs[:2], many[:2], s.PAUSE_MAX["tender"])
    assert out[1][0] - out[0][1] > alone[1][0] - alone[0][1], "eight long pauses were each kept as long as one"
    print("the pauses of a short don't add up to a drag: ok")

    # 1b2. lines left out between two thoughts: a breath from the speaker's own silence, clear of the left-out words
    def turn(first, g0, g1, ns, want=0.75):
        ws = [w(first, 0.5, 1.0), w("Left", g0, g0 + 0.3), w("out.", g1 - 0.3, g1), w("Next.", ns, ns + 0.5)]
        a, b = s.breathe([(0.4, 1.12), (ns - 0.14, ns + 0.6)], ws, 1.0, turn=want)
        assert a[1] <= g0 - 0.1 and b[0] >= g1 + 0.1, ("the left-out words were let in", a, b)
        return (a[1] - 1.0) + (ns - b[0])
    assert abs(turn("One.", 4.0, 5.0, 6.5) - 0.75) < 0.02, "a finished thought gets its breath"
    assert abs(turn("One.", 1.25, 5.0, 6.5) - 0.75) < 0.02, "from before the next line, when that's where it is"
    assert abs(turn("One", 4.0, 5.0, 6.5) - 0.26) < 0.01, "not in the middle of a sentence"
    assert abs(turn("One.", 4.0, 5.0, 6.5, 0) - 0.26) < 0.01, "only when it's asked for"
    print("two thoughts with lines left out between them get a breath: ok")

    # 1b3. a line that plays slower or faster: everything after it moves by the same amount, on every clock
    ws = [w("One.", 0.2, 1.0), w("Slow?", 1.4, 2.0), w("Fast?", 2.4, 3.0)]
    sp = s.tempo_spans([[1, 0.5], [2, 2.0], [9, 0.5]], {0: ws[0], 1: ws[1], 2: ws[2]}, ws, [(0.0, 3.4, 0.0)], 3.4)
    assert [(round(a, 1), round(b, 1), f) for a, b, f in sp] == [(1.2, 2.2, 0.5), (2.2, 3.1, 2.0)], sp
    assert abs(s.tempo_time(1.0, sp) - 1.0) < 1e-6 and abs(s.tempo_time(2.2, sp) - 3.2) < 0.02
    assert abs(s.tempo_time(3.4, sp) - (3.4 + 1.0 - 0.45)) < 0.05, s.tempo_time(3.4, sp)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "v.wav"
        media.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:r=48000:d=3.4", str(src)])
        media.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=90x160:r=30:d=3.4", str(src.with_suffix(".mp4"))])
        for ext, vid in ((".wav", False), (".mp4", True)):
            got = media.probe(s.retime(src.with_suffix(ext), Path(tmp) / f"out{ext}", sp, 3.4, vid)).duration if vid else \
                wave.open(str(s.retime(src, Path(tmp) / "out.wav", sp, 3.4, False))).getnframes() / 48000
            assert abs(got - s.tempo_time(3.4, sp)) < 0.06, (ext, got)
        # a click after a slowed line lands where the picture puts it, to a few thousandths of a second
        clicks = "+".join(f"between(t,{2.3 + k / 10},{2.301 + k / 10})" for k in (0,))
        media.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='0.02*sin(900*t*(1+t))+0.9*({clicks})':s=48000:d=3.4", str(src)])
        for sp2 in ([(0.2, 0.9, 0.5), (1.2, 2.0, 0.65)], [(0.2, 0.9, 1.5), (1.2, 2.0, 0.8)]):
            with wave.open(str(s.retime(src, Path(tmp) / "click.wav", sp2, 3.4, False))) as f:
                y = np.frombuffer(f.readframes(f.getnframes()), np.int16)
            at = int(np.argmax(np.abs(y.astype(int)))) / 48000
            assert abs(at - s.tempo_time(2.3, sp2)) < 0.006, (at, s.tempo_time(2.3, sp2))
    print("a line can play slower or faster, voice and picture together: ok")

    assert s.clusters([(215.0, 217.0), (262.0, 264.0), (266.0, 270.0)]) == [(215.0, 217.0), (262.0, 270.0)]
    assert s.clusters([(5.0, 6.0), (1.0, 2.0)]) == [(1.0, 6.0)], "pieces can come out of order"

    ws = [w("Mine.", 0.2, 0.6), w("Left", 1.8, 2.0), w("out.", 2.0, 2.4), w("End.", 2.6, 3.0)]
    assert s.segments(ws, 0, 3.2, [[1.75, 2.5]], held=[(0.2, 0.6)])[0][1] > 1.7, "a held look was cut with the next line"
    assert s.segments(ws, 0, 3.2, [[1.75, 2.5]])[0][1] < 1.2

    # a short pause after a small word is them finding the next one: the caption keeps the phrase together
    ws = [w("important", 0.0, 0.5), w("person", 0.5, 0.9), w("in", 0.9, 1.05), w("the", 1.75, 1.85), w("universe.", 1.85, 2.6)]
    pages = [" ".join(x["w"] for x in p) for p in s.phrases(ws)]
    assert not any(p.endswith(" in") for p in pages), pages
    ws = [w("How", 0.0, 0.3), w("should", 0.3, 0.6), w("I", 0.6, 0.8), w("pause?", 3.3, 3.8)]
    assert len(s.phrases(ws)) == 2, "a long pause still keeps the next word back"

    # 1c. word edges come from the sound: a word stretched over the silence after it is pulled in
    with tempfile.TemporaryDirectory() as tmp:
        sr, x = 8000, np.random.default_rng(1).normal(0, 1e-4, 8000 * 5)
        for a, b in ((1.0, 1.4), (3.0, 3.4)):
            x[int(a * sr):int(b * sr)] += 0.3 * np.sin(2 * np.pi * 300 * np.arange(int((b - a) * sr) + 1)[:int(b * sr) - int(a * sr)] / sr)
        p = Path(tmp) / "a.wav"
        with wave.open(str(p), "wb") as f:
            f.setnchannels(1), f.setsampwidth(2), f.setframerate(sr)
            f.writeframes((x * 32767).astype(np.int16).tobytes())
        got = s.snug_words([w("One", 1.0, 2.4), w("two.", 2.4, 3.4)], p, 0.0, 0.5, 4.5)
        assert abs(got[0]["e"] - 1.45) < 0.06 and abs(got[1]["s"] - 2.97) < 0.06, got
        assert got[0]["s"] >= 1.0 and got[1]["e"] <= 3.4, "an edge moved outward"
        # a word written across the whole pause goes to the side its voice is on, the rest to its neighbour,
        # so cutting the pause never takes a word out of the captions that is still heard
        got = s.snug_words([w("I'm", 1.0, 1.2), w("a", 1.2, 3.1), w("pastor.", 3.1, 3.4)], p, 0.0, 0.5, 4.5)
        assert abs(got[1]["e"] - 1.45) < 0.06 and abs(got[2]["s"] - 2.97) < 0.06, got
        got = s.snug_words([w("I", 1.0, 1.3), w("am", 1.3, 3.3), w("one.", 3.3, 3.4)], p, 0.0, 0.5, 4.5)
        assert abs(got[0]["e"] - 1.45) < 0.06 and abs(got[1]["s"] - 2.97) < 0.06, got
    print("word edges are measured from the sound: ok")

    # 1d. a speaker who turns away on the first line: the picture starts on their eyes, never otherwise
    ts = [round(9.4 + i / 10, 1) for i in range(18)]
    assert 0.3 <= s.eye_lead(10.0, [(t, 0.05 if t < 9.95 else 0.7) for t in ts]) <= 0.5
    assert s.eye_lead(10.0, [(t, 0.05) for t in ts]) == 0, "facing the lens already"
    assert s.eye_lead(10.0, [(t, 0.7) for t in ts]) == 0, "never faced the lens"
    ey = lambda shut: [(round(9.6 + i / 15, 2), 0.0 if any(a <= 9.6 + i / 15 <= b for a, b in shut) else 0.9)  # noqa: E731
                       for i in range(10)]
    assert 0.25 <= s.blink_lead(10.0, ey([(9.98, 10.1)])) <= 0.35, "the first word lands on a blink"
    assert s.blink_lead(10.0, ey([])) == 0, "eyes open already"
    assert s.blink_lead(10.0, ey([(9.5, 10.1)])) == 0, "shut long before it too"
    print("a short opens on the speaker's eyes when they turn away on the first line: ok")

    # 2. the cut lands where the picture is the same on both sides
    words = [w("One.", 0.5, 1.0), w("Two.", 5.0, 5.5)]
    pics = {n: np.full((9, 16), float((n * 37) % 200), np.float32) for n in range(0, 100)}
    pics[round(1.4 * 15)] = pics[round(4.8 * 15)] = np.full((9, 16), 90.0, np.float32)
    out = s.breathe(s.segments(words, 0.4, 5.6), words, 0.9, pics)
    fa, fb = pics[round(out[0][1] * 15)], pics[round(out[1][0] * 15)]
    assert np.abs(fa - fb).mean() < 5, out
    print("the cut is placed where the pose matches: ok")

    # 3. words left out on purpose stay out
    words = [w("One.", 0.5, 1.0), w("Um.", 2.0, 2.3), w("Two.", 4.0, 4.5)]
    segs = [(0.4, 1.3), (3.9, 4.6)]
    assert s.breathe(segs, words, 0.9) == segs
    print("a cut around dropped words isn't moved: ok")

    # 4. an ending waits for the speaker to face the lens, never into their next words
    yaws = [(i / 6, 0.6 if i / 6 < 11.0 else 0.05) for i in range(54, 84)]
    end = s.settle_end(10.8, 10.0, None, yaws)
    assert 11.3 < end < 12.2, end
    assert s.settle_end(10.8, 10.0, 11.2, yaws) <= 11.1
    assert s.settle_end(10.8, 10.0, None, [(t, 0.6) for t, _ in yaws]) == 10.8
    assert s.settle_end(12.5, 11.7, None, yaws) == 12.5
    print("endings come back to the lens, and stop before the next words: ok")

    # 5. a number stays with what it counts
    ws = [w(x, i * 0.4, i * 0.4 + 0.35) for i, x in enumerate("I basically took two weeks and built it".split())]
    pages = [" ".join(x["w"] for x in p) for p in s.phrases(ws)]
    assert not any(p.endswith(" two") for p in pages), pages
    print("captions keep a number with its noun:", pages, "ok")

    # 6. a more saturated second camera: skin and a grey top both land on camera A's
    skin_a, top_a = np.array([200.0, 150, 138]), np.array([222.0, 223, 233])
    m = media.fit_look(skin_a, np.array([211.0, 136, 108]), top_a, np.array([231.0, 230, 226]))
    assert m is not None
    assert np.abs(m @ [211.0, 136, 108] - skin_a).max() < 16 and np.abs(m @ [231.0, 230, 226] - top_a).max() < 16
    x = m @ [231.0, 230, 226]
    assert x.max() - x.min() < 16, f"a grey top was tinted: {x}"
    print("camera B matched on skin and clothes together: ok")


if __name__ == "__main__":
    main()

# a phone's lifted shadows are brought down to the main camera's; equal ones are left alone
from clipengine.media import match_shadows
assert match_shadows(15, 16) == "", "shadows that already match were changed"
assert match_shadows(15, 30).startswith("curves="), "lifted shadows weren't matched"
from clipengine.media import room_look
assert room_look("colorchannelmixer=rr=1:gg=1," + match_shadows(15, 30)) == "colorchannelmixer=rr=1:gg=1", "the room stayed dark"
assert room_look("") == ""
print("camera B's shadows match the main camera: ok")

# a word the transcript put before a long pause, when it was said after it, is never cut out as silence
from clipengine import episode as _ep  # noqa: E402
_sr = 48000
_x = np.random.default_rng(3).normal(0, 1e-4, 9 * _sr).astype(np.float32)
_tone = lambda a, b: _x.__setitem__(slice(int(a * _sr), int(b * _sr)),  # noqa: E731
                                    0.2 * np.sin(2 * np.pi * 200 * np.arange(int(b * _sr) - int(a * _sr)) / _sr).astype(np.float32))
for _a, _b in ((1, 1.4), (1.45, 1.9), (1.95, 2.8), (4.6, 5.1), (5.9, 6.3), (6.35, 7.0)):
    _tone(_a, _b)
_x[int(5.45 * _sr):int(5.5 * _sr)] += 0.05                  # a click: not a word
_w = [{"w": "How", "s": 1.0, "e": 1.4}, {"w": "should", "s": 1.45, "e": 1.9}, {"w": "I", "s": 1.95, "e": 2.4},
      {"w": "pause?", "s": 2.4, "e": 4.0}, {"w": "Next", "s": 5.9, "e": 6.3}, {"w": "thing.", "s": 6.35, "e": 7.0}]
_n = _ep.real_edges(_w, _x)
assert abs(_n[3]["s"] - 4.6) < 0.1 and abs(_n[3]["e"] - 5.1) < 0.15, _n[3]
assert _n[2]["e"] > 2.7, "the word before keeps the end of its own sound"
assert _n[4]["s"] > 5.8
_s = [{"id": 0, "w0": 0, "w1": 3, "text": "How should I pause?"}, {"id": 1, "w0": 4, "w1": 5, "text": "Next thing."}]
_in = lambda p, a, b: any(q["s"] <= a and q["e"] >= b for q in p)  # noqa: E731
_p = _ep.plan_edit(_n, _s, set(), _x, 9.0)
assert _in(_p, 4.62, 5.08), ("the word said after the pause was cut out", _p)
assert not _in(_p, 1.0, 5.0), "an ordinary long pause is still shortened"
assert _in(_ep.plan_edit(_n, _s, set(), _x, 9.0, hold=[0]), 1.0, 5.0), "a held pause plays whole"
# lines said thinking out loud keep their own pauses, up to a limit; a very long one is still shortened
_uw = [{"w": "one", "s": 1.0, "e": 1.4}, {"w": "two", "s": 2.8, "e": 3.2}, {"w": "three.", "s": 6.4, "e": 6.8}]
_us = [{"id": 0, "s": 1.0, "e": 6.8, "w0": 0, "w1": 2}]
assert not _in(_ep.plan_edit(_uw, _us, set(), _x, 9.0), 1.4, 2.8)
_up = _ep.plan_edit(_uw, _us, set(), _x, 9.0, unhurried=[0])
assert _in(_up, 1.0, 3.2) and not _in(_up, 3.2, 6.4), _up
print("unhurried lines keep their pauses: ok")
assert not _in([{"s": a, "e": b} for a, b in s.segments(_n, 1.0, 7.0)], 1.0, 5.0)
assert _in([{"s": a, "e": b} for a, b in s.segments(_n, 1.0, 7.0, held=[(1.0, 5.1)])], 1.0, 5.0)
print("a late word is found, and a held pause plays whole: ok")

# the recording is held against the edit: a word the cuts lost is named, whatever the transcript says
_x8 = _x.reshape(-1, 6).mean(axis=1).astype(np.float32)
_segs = [(1.0, 2.9), (5.8, 7.1)]                             # the late "pause?" (4.6-5.1 s) is not in it
_lost = s.lost_voice(_segs, _w, [], _x8, 0.0)
assert len(_lost) == 1 and abs(_lost[0]["at"] - 4.6) < 0.1 and "pause?" in _lost[0]["near"], _lost
assert s.lost_voice(_segs, _w, [(4.6, 5.1)], _x8, 0.0) == [], "a line left out on purpose isn't lost"
assert s.lost_voice([(1.0, 5.2), (5.8, 7.1)], _w, [], _x8, 0.0) == []
_x9 = np.where((np.arange(len(_x8)) / 8000 > 3.2) & (np.arange(len(_x8)) / 8000 < 3.8),
               np.convolve(np.random.default_rng(5).normal(0, 0.12, len(_x8)), np.ones(6) / 6, "same"), _x8).astype(np.float32)
assert [x["word"] for x in s.lost_voice(_segs, _w, [], _x9, 0.0)] == [False, True], "a loud rustle isn't a word, but is named"
import tempfile as _tf  # noqa: E402
from clipengine import quality as _q  # noqa: E402
with _tf.TemporaryDirectory() as _d:
    _q.write_readme(Path(_d), [])
    _q.readme_episode(Path(_d), _lost)
    _r = (Path(_d) / "READ ME FIRST.md").read_text()
    assert "Words may be missing" in _r and "pause?" in _r
    _q.readme_episode(Path(_d), [{**_lost[0], "word": False}])
    _r = (Path(_d) / "READ ME FIRST.md").read_text()
    assert "Words may be missing" not in _r and "probably a chair" in _r
    _q.readme_episode(Path(_d), [])
    _r = (Path(_d) / "READ ME FIRST.md").read_text()
    assert "Words may be missing" not in _r and _r.count("## The full episode") == 1
print("lost words are named: ok")

# a false start inside a sentence is cut by its seconds; the rest of the sentence stays
_f = [{"w": w, "s": a, "e": a + 0.3} for w, a in (("Done.", 0.0), ("And", 1.0), ("like,", 1.4), ("I", 2.0), ("stayed.", 2.4))]
_fs = [{"id": 0, "s": 0.0, "e": 0.3}, {"id": 1, "s": 1.0, "e": 2.7}]
_g = s.segments(_f, 0.0, 2.7, [[0.95, 1.8]], _fs)
assert len(_g) == 2 and _g[0][1] < 0.95 and 1.7 <= _g[1][0] <= 2.0 and _g[1][1] >= 2.7, _g
assert len(s.segments(_f, 0.0, 2.7, [1], _fs)) == 1
# a caption leaves with its picture
_c = s.caption_ass([{"w": "Built", "s": 0.0, "e": 0.4}, {"w": "it.", "s": 0.4, "e": 0.9}], 4.0, cuts=[1.0])
assert ",0:00:01.00,Cap" in _c, _c[-200:]
print("false starts and captions at cuts: ok")
# an ending can be set shorter than the usual breath
assert abs(s.segments(_f, 0.0, 2.7, None, _fs, end_hold=0.1)[-1][1] - 2.8) < 0.01
print("set endings: ok")

# a line held open keeps its caption through the pause
_p = [{"w": "How", "s": 0.0, "e": 0.3}, {"w": "long", "s": 0.3, "e": 0.7}, {"w": "now?", "s": 3.0, "e": 3.4}]
_ln = lambda **k: [x for x in s.caption_ass(_p, 5.0, **k).split("\n") if x.startswith("Dialogue")]  # noqa: E731
assert "0:00:01.15" in _ln()[0] and "0:00:02.95" in _ln(held=[(0.0, 3.4)])[0], _ln(held=[(0.0, 3.4)])
print("held captions: ok")

# a dropped line takes all its words with it, wherever the sound put their edges
_d = [{"w": "Go.", "s": 0.0, "e": 0.4}, {"w": "What", "s": 0.5, "e": 1.1}, {"w": "else?", "s": 1.1, "e": 1.6}, {"w": "Now.", "s": 1.7, "e": 2.1}]
_dl = [{"id": 0, "s": 0.0, "e": 0.4, "w0": 0, "w1": 0}, {"id": 1, "s": 1.0, "e": 1.6, "w0": 1, "w1": 2}, {"id": 2, "s": 1.7, "e": 2.1, "w0": 3, "w1": 3}]
_dg = s.segments(_d, 0.0, 2.1, [1], _dl)
assert not any(a <= 0.8 <= b for a, b in _dg) and len(_dg) == 2 and _dg[0][1] <= 0.5, _dg
print("dropped lines: ok")
# a half-said line waits with dots that arrive one at a time; an ordinary line, or a short wait, gets none
_h = _ln(held=[(0.0, 3.4)])[0]
_at = [int(x) for x in re.findall(r"\\t\((\d+),", _h)]
assert _h.count("}.") == 3 and _at == sorted(_at) and _at[-1] < 2950, _h
assert "}." not in _ln()[0], _ln()[0]
print("held line's dots: ok")
