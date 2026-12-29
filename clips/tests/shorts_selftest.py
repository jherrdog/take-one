"""Checks for the human-style shorts (clipengine.shorts): pacing, caption pages, a tiny render."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import shorts  # noqa: E402
from clipengine.media import probe  # noqa: E402

said = ("One week ago, I went to bed thinking the world was one way. Um, and today I wake up thinking "
        "the world is very different.").split()
words, t = [], 0.5
for w in said:
    words.append({"w": w, "s": t, "e": t + 0.28, "p": 0.9})
    t += 0.34 + (0.9 if w.endswith(".") else 0)       # a long pause after each sentence
sents = [{"id": 0, "s": words[0]["s"], "e": words[11]["e"]}, {"id": 1, "s": words[12]["s"], "e": words[-1]["e"]}]

segs = shorts.segments(words, 0.3, t, sentences=sents, end_hold=1.0)
assert len(segs) == 2, segs                                    # the long pause is cut
assert segs[0][1] - words[11]["e"] >= shorts.SENTENCE_TAIL - 0.01   # a breath after the finished sentence
assert segs[1][1] - words[-1]["e"] >= 0.99                     # a held beat at the very end
print("pacing: ok")

_t = [{"w": x, "s": i * 0.3, "e": i * 0.3 + 0.28} for i, x in enumerate("I wasn't sure if I could do it.".split())]
_p = [" ".join(x["w"] for x in p) for p in shorts.phrases(_t)]
assert not any(p.lower().endswith((" if", " that", " so")) for p in _p), _p
_sh = [{"s": i * 4.0, "e": i * 4.0 + 4.0, "emph": False, "side": i in (0, 8)} for i in range(10)]
_an = shorts.choose_angles(_sh, True, "tender")
assert _an[8] == 1 and _an[0] == 0 and _an[9] == 0, _an      # a "side" line gets camera B, but never the first line
assert shorts.choose_angles(_sh, False, "tender") == [0] * 10
_yb = [(t / 4, 0.1 if 20 <= t <= 36 or t in (50, 51) else 0.7) for t in range(80)]
assert shorts.facing_stretches(_yb, [(t / 4, 0.5) for t in range(80)]) == [(5.0, 9.0)]     # a glance (0.25 s) isn't talking to it
assert shorts.facing_stretches(_yb, [(t / 4, 0.0) for t in range(80)]) == []               # still facing camera A
_top, _low = shorts.split_views((3840, 2160), (3840, 2160), (0.5, 0.4, 0.12), 0.3)
assert _top[1] == 2160 and _top[0] < 3840 and abs(_top[0] / _top[1] - shorts.W / shorts.SPLIT_AT) < 0.01, _top
assert abs(_low[0] / _low[1] - shorts.W / (shorts.H - shorts.SPLIT_AT)) < 0.01 and _low[2] >= 0 and _low[1] + _low[3] <= 2160, _low
_chin = shorts.SPLIT_AT + ((0.4 + 0.06) * 2160 - _low[3]) * shorts.W / _low[0]
assert _chin < shorts.CAP_Y - 40, f"a split's captions would cover the face: chin at {_chin:.0f}"
_all = [{"w": x} for x in "I want you to teach me and tell me, please. How should I pause? So then we go.".split()]
_kept = [{**_all[i], "n": i} for i in (4, 5, 10, 11, 12, 13, 15, 16, 17)]
assert " ".join(w["w"] for w in shorts.close_sentences(_kept, _all)) == "teach me. How should I pause? Then we go."
assert shorts.close_sentences([{**w, "n": i} for i, w in enumerate(_all)], _all)[7]["w"] == "tell"      # nothing left out: untouched
_w = {"x": 1300.0, "y": 0.0, "w": 1214, "h": 2160, "fx": 0.6}
assert shorts.pull_view(-1, _w, 3840, 2160, 0.6) == (1300.0, 0.0, 1214)                # starts on the shot's own crop
_x, _y, _v = shorts.pull_view(2, _w, 3840, 2160, 0.6)
assert abs(_v - 2700) < 1 and _y < 0 <= _x <= 3840 - _v and abs((1300 + 0.6 * 1214 - _x) / _v - 0.6) < 0.01
_g = [shorts.pull_view(u / 10, _w, 3840, 2160, 0.6)[2] for u in range(11)]
assert _g == sorted(_g), "a pull-back never closes in again"
_rm = [{**x, "room": i in (0, len(_sh) - 1)} for i, x in enumerate(_sh)]
_ra = shorts.choose_angles(_rm, True, "lift")
assert _ra[0] == _ra[-1] == 1 and shorts.choose_angles(_rm, False, "lift")[0] == 0   # showing the place: first or last too
_se = {i: {"s": i * 3.0, "e": i * 3.0 + 1.5} for i in range(6)}
assert shorts.stretches([3, 1, 2, 5, 9], _se) == [(3.0, 10.5), (15.0, 16.5)], "lines in a row are one stretch"
assert shorts.stretches([5, [3.2, 4.1]], _se) == [(3.2, 4.1), (15.0, 16.5)], "part of a line, by its seconds"
assert shorts.stretches([1, 1, 2], _se) == [(3.0, 7.5)], "a line named twice"
_sh = [{"s": i * 4.0, "e": i * 4.0 + 4.0, "emph": False} for i in range(6)]
_n = shorts.choose_angles(_sh, True, "lift").index(1)
_sh[_n]["lens"] = True
assert shorts.choose_angles(_sh, True, "lift")[_n] == 0      # a held pause is played to the lens
pages = [" ".join(x["w"] for x in p) for p in shorts.phrases(words)]
assert pages[0] == "One week ago,", pages
assert all(len(p.split()) <= 8 for p in pages), pages
_say = lambda t, step=0.24: [{"w": w, "s": i * step, "e": i * step + step - 0.03} for i, w in enumerate(t.split())]  # noqa: E731
for _t2, _bad in (("I want you to teach me and tell me what I should do.", "teach | me"),
                  ("I basically took two weeks and built it all out.", "basically | took"),
                  ("And here is the amazing thing about it all.", "the | amazing"),
                  ("And a lot of it wasn't worry about him.", "wasn't | worry"),
                  ("And a lot of it wasn't worry about him.", "worry | about"),
                  ("And here's the funny thing is I'm a night owl.", "| is"),
                  ("I was not sure he would become the kind of cook that he is.", "kind | of"),
                  ("And the reason he had to go was simple enough.", "had | to"),
                  ("The most powerful people in town were the ones most at odds with him.", "were | the"),
                  ("It took so long and then here we are in a hurry.", "here | we"),
                  ("It is about to be a part of the world we know.", "be | a")):
    _q = " | ".join(" ".join(x["w"] for x in p) for p in shorts.phrases(_say(_t2)))
    assert _bad not in _q, _q
_q = shorts.phrases([{"w": "How", "s": 0, "e": 0.3}, {"w": "I", "s": 0.3, "e": 0.8}, {"w": "pause?", "s": 2.5, "e": 3.0}])
assert [x["w"] for x in _q[-1]] == ["pause?"], "a word said after a long pause isn't shown before it"
assert not any(p.split()[-1].lower() in shorts.WEAK for p in pages if not p.endswith((".", ","))), pages
assert all("Um" not in p.split() for p in pages), pages
ass = shorts.caption_ass(words, t, ["different"], launch=True, last_word_end=words[-1]["e"])
from clipengine.brand import SHOW_NAME
assert SHOW_NAME in ass and "different" in ass
print("captions:", " | ".join(pages))

# a tiny render: a 16:9 "camera" with a face-ish blob, audio, launch tag, badge
from scratch import scratch  # noqa: E402
tmp = Path(scratch())
cam = tmp / "cam.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={t + 2:.1f}",
                "-f", "lavfi", "-i", f"sine=f=220:d={t + 2:.1f}", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-shortest", str(cam)], check=True)
v = probe(cam)
clip = {"start": 0.3, "end": t, "title": "Self test", "keywords": ["different"], "launch": True, "emphasis": [1]}
# light clothes behind the captions are dimmed, skin and dark clothes are not
import subprocess as _sp  # noqa: E402
from PIL import Image as _I  # noqa: E402
for _c, _on in (("0xDADADA", True), ("0x303030", False)):
    _sp.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color={_c}:s=1080x1920:d=2:r=5", str(tmp / "sh.mp4")], check=True)
    _p = shorts.caption_shade(tmp / "sh.mp4", tmp / "sh.png")
    assert bool(_p) is _on, _c
    if _p:
        _al = _I.open(_p)
        assert _al.getpixel((540, 460)) == 0 and 30 < _al.getpixel((540, shorts.CAP_Y)) <= 72
        _im = _I.new("RGB", (1080, 1920), (218, 218, 218))
        _im.paste((226, 180, 150), (0, 0, 540, 1920))             # light skin on the left half
        _im.save(tmp / "skin.png")
        _sp.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp / "skin.png"), "-i", str(_p), "-filter_complex",
                 shorts.shade_filter("[0:v]", "[1:v]", "[v]"), "-map", "[v]", "-frames:v", "1", str(tmp / "dim.png")], check=True)
        _d = _I.open(tmp / "dim.png").convert("RGB")
        assert _d.getpixel((800, 1335))[1] < 185 and _d.getpixel((800, 300))[1] > 210, "pale cloth low in the frame is dimmed"
        assert abs(_d.getpixel((200, 1335))[0] - 226) < 8, "skin keeps its light"
for _said, _never in (("Remind the person that they exist do you realize that is the great antidote.", " do"),
                      ("And I encourage all of you sitting in this room right now.", " all")):
    _q = [" ".join(x["w"] for x in p) for p in shorts.phrases([{"w": x, "s": i * 0.3, "e": i * 0.3 + 0.28} for i, x in enumerate(_said.split())])]
    assert not any(p.endswith(_never) for p in _q), _q
_bw = [{"w": x, "s": i * 0.3, "e": i * 0.3 + 0.28} for i, x in enumerate("The biggest challenge that I faced in this journey is mammoth mountain moments.".split())]
for _pg in shorts.phrases(_bw):                             # few letters can still be wide: no line runs under the apps' buttons
    _tx = [x["w"] for x in _pg]
    _k = shorts._balance(_tx) if shorts._cap_px(" ".join(_tx)) > shorts.CAP_MAX_PX else len(_tx)
    assert all(shorts._cap_px(" ".join(x)) <= shorts.CAP_MAX_PX for x in (_tx[:_k], _tx[_k:]) if x), _tx
_c = [{"w": w, "n": n} for n, w in ((0, "He"), (1, "left,"), (4, "I"), (5, "stayed."))]
assert [w["w"] for w in shorts.close_sentences(_c, [{"w": w} for w in "He left, and just, I stayed.".split()])] == ["He", "left.", "I", "stayed."]
print("captions over light clothes: ok")
res = shorts.render_short(1, clip, [(v, 0.0)], cam, 0.0, words, tmp / "work", tmp, "short-selftest",
                          log=lambda *a, **k: None, sentences=sents)
out = probe(tmp / res["file"])
assert (out.width, out.height) == (1080, 1920), (out.width, out.height)
assert abs(out.duration - res["length"]) < 0.2, (out.duration, res["length"])
print(f"render: ok ({res['length']}s, {res['shots']} shots)")
# the same short again, with one thing changed: only the shots that differ are rendered
_notes = []
_real, _n = shorts.render_shot, []
def _counted(*a, **k):
    _n.append(1)
    return _real(*a, **k)
_counted.__name__ = "render_shot"
shorts.render_shot = _counted
_again = shorts.render_short(1, {**clip, "caption": "new words"}, [(v, 0.0)], cam, 0.0, words, tmp / "work", tmp, "short-selftest",
                             log=lambda *a, **k: _notes.append(a[0]), sentences=sents)
assert not _n and any("already made" in x for x in _notes) and _again["length"] == res["length"], (_n, _notes)
shorts.render_short(1, {**clip, "push": 0.01}, [(v, 0.0)], cam, 0.0, words, tmp / "work", tmp, "short-selftest",
                    log=lambda *a, **k: None, sentences=sents)
assert _n, "a changed push is a new shot"
shorts.render_shot = _real
print("unchanged shots are used again: ok")
# a slowed line leaves the voice a hair short: the sound still lasts as long as the picture, so the music can fade
_sl = shorts.render_short(3, {**clip, "launch": False, "tempo": [[1, 0.65]]}, [(v, 0.0)], cam, 0.0, words, tmp / "work", tmp,
                          "short-slowed", log=lambda *a, **k: None, sentences=sents)
_len = {ln.split(",")[0]: float(ln.split(",")[1]) for ln in _sp.run(
    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "csv=p=0", str(tmp / _sl["file"])],
    capture_output=True, text=True).stdout.split()}
assert abs(_len["audio"] - _len["video"]) < 0.05, _len
print("sound as long as the picture: ok", _len)
# later lines played first, ending on a line they talked straight on from: what follows the ending is silent there
# only, not in the piece that played it first (a short once ran 18 s with no voice and no captions)
_cut = (words[11]["e"] + words[12]["s"]) / 2
_o = shorts.render_short(4, {**{k: q for k, q in clip.items() if k not in ("start", "end")}, "launch": False, "music": "none",
                             "pieces": [[words[6]["s"] - 0.02, _cut], [words[0]["s"], words[5]["e"] + 0.01]], "start": 0, "end": _cut},
                         [(v, 0.0)], cam, 0.0, words, tmp / "work", tmp, "short-order", log=lambda *a, **k: None, sentences=sents)
_got = [w["w"].strip(".,").lower() for w in _o["_qa"]["words"]]
_want = [w["w"].strip(".,").lower() for w in words[6:12] + words[:6]]
assert _got == _want, (_got, _want)
def _level(at):
    e = _sp.run(["ffmpeg", "-hide_banner", "-ss", str(at), "-t", "0.8", "-i", str(tmp / _o["file"]), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True, text=True).stderr
    return float(e.split("mean_volume:")[1].split()[0])
assert _level(0.3) > -30, _level(0.3)
# they run straight on after the last line: the next word has begun when the sound goes silent, and isn't captioned
_run = [{**w, "s": 0.5 + i * 0.34, "e": 0.84 + i * 0.34} for i, w in enumerate(words)]
_o = shorts.render_short(5, {"start": _run[0]["s"], "end": _run[5]["e"], "title": "t", "music": "none", "end_beat": 1.0}, [(v, 0.0)], cam, 0.0,
                         _run, tmp / "work", tmp, "short-stray", log=lambda *a, **k: None)
_got = [w["w"].strip(".,").lower() for w in _o["_qa"]["words"]]
assert _got == [w["w"].strip(".,").lower() for w in _run[:6]], _got
print("pieces out of order keep their voice: ok")
print(json.dumps({k: res[k] for k in ("length", "jump_cuts", "shots", "style")}))

# two cameras (the studio): B comes in on a new thought, never for the first or last line
long_said = ("This is the first thought and it runs a while. Here is the second thought that keeps going on. "
             "A third thought arrives right here for us. And the last line lands.").split()
lw, t2 = [], 0.4
for w in long_said:
    lw.append({"w": w, "s": t2, "e": t2 + 0.3, "p": 0.9})
    t2 += 0.36
shots = shorts.split_for_angles([{"s": 0.3, "e": t2, "emph": False}], lw)
ang = shorts.choose_angles(shots, True)
assert len(shots) >= 3 and ang[0] == 0 and ang[-1] == 0 and 1 in ang, (shots, ang)
print("angles:", ang)
camb = tmp / "camb.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"smptebars=s=1280x720:r=30:d={t2 + 2:.1f}",
                "-c:v", "libx264", "-preset", "ultrafast", str(camb)], check=True)
cama = tmp / "cama.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={t2 + 2:.1f}",
                "-f", "lavfi", "-i", f"sine=f=220:d={t2 + 2:.1f}", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-shortest", str(cama)], check=True)
lclip = {"start": 0.3, "end": t2, "title": "Two cams", "launch": False, "music": "none"}
hum = tmp / "hum.wav"     # his voice stand-in plus a 60 Hz furnace hum and its harmonic
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f=440:d={t2 + 2:.1f}",
                "-f", "lavfi", "-i", f"sine=f=60:d={t2 + 2:.1f}", "-f", "lavfi", "-i", f"sine=f=180:d={t2 + 2:.1f}",
                "-filter_complex", "[0]volume=0.0[a];[1]volume=0.05[b];[2]volume=0.03[c];[a][b][c]amix=3:normalize=0",
                str(hum)], check=True)
assert "bandreject" in shorts.hum_notches(hum, 0, 3), "hum not found"
res2 = shorts.render_short(2, lclip, [(probe(cama), 0.0)], cama, 0.0, lw, tmp / "work", tmp, "short-twocam",
                           log=lambda *a, **k: None, angle_b=[(probe(camb), 0.0)])
assert res2["angles"] == [1, 2] and res2["look"] == "studio" and res2["voice"] == "mv7", res2
print("two cameras: ok", res2["shots"], "shots")

# personal lines named in the plan stay on the lens
_pl = [{"s": 0.0, "e": 8.0, "emph": False}, {"s": 8.0, "e": 11.0, "emph": False}, {"s": 11.0, "e": 20.0, "emph": False}]
assert shorts.choose_angles(_pl, True)[1] == 1
_pl[1]["lens"] = True
assert shorts.choose_angles(_pl, True)[1] == 0
print("lens lines: ok")

# the first seconds belong to the lens
_fl = [{"s": 0.0, "e": 3.2, "emph": False}, {"s": 3.2, "e": 7.0, "emph": False}, {"s": 7.0, "e": 10.0, "emph": False},
       {"s": 10.0, "e": 30.0, "emph": False}]
assert shorts.choose_angles(_fl, True)[:3] == [0, 0, 1], shorts.choose_angles(_fl, True)
print("first look: ok")
# the plan's own key words are coloured even when they're small ones, and an early first line is up from frame one
_c = shorts.caption_ass(_say("A lot of it was worry about me."), 4.0, keywords=["me"])
assert r"}me." in _c.replace("&}", "}"), _c[-300:]
_off = lambda d: [ln.split(",")[1] for ln in shorts.caption_ass([{**w, "s": w["s"] + d, "e": w["e"] + d} for w in _say("We built this.")], 5.0).split("\n") if ln.startswith("Dialogue")][0]  # noqa: E731
assert _off(0.45) == "0:00:00.00" and _off(1.2) != "0:00:00.00"
print("key words and first caption: ok")
