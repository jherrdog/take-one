"""Self-test: a Sony camera (FX30) is camera A and an iPhone camera B, Sony clips come in from the memory
card (the card untouched), and camera B's colour is matched to camera A's."""
import datetime as dt
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import __main__ as engine, card, media, reframe  # noqa: E402


def video(path: Path, seconds: float, colour: str = "0x808080", brand: str = "", meta: dict | None = None,
          size: str = "320x180") -> Path:
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s={size}:r=30:d={seconds}",
           "-f", "lavfi", "-i", f"sine=f=440:d={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-shortest"]
    if brand:
        cmd += ["-brand", brand]
    for k, v in (meta or {}).items():
        cmd += ["-metadata", f"{k}={v}"]
    if meta:
        cmd += ["-movflags", "use_metadata_tags"]
    subprocess.run(cmd + [str(path)], check=True)
    return path


from scratch import scratch  # noqa: E402
tmp = Path(scratch())
try:
    # 1. which camera made a file
    sony = video(tmp / "C0001.MP4", 3, brand="XAVC")
    iphone = video(tmp / "IMG_0042.MOV", 3, meta={"com.apple.quicktime.make": "Apple",
                                                  "com.apple.quicktime.model": "iPhone 18 Pro"}, size="640x360")
    assert media.camera_make(sony) == "sony", media.camera_make(sony)
    assert media.camera_make(iphone) == "apple", media.camera_make(iphone)
    print("a Sony clip and an iPhone video are told apart by what they say about themselves: ok")

    # 2. the Sony is camera A even when the iPhone's file is bigger, and the iPhone is B
    raw = tmp / "ep" / "Raw"
    raw.mkdir(parents=True)
    shutil.copy2(sony, raw / "C0001.MP4")
    shutil.copy2(iphone, raw / "IMG_0042.MOV")
    assert (raw / "IMG_0042.MOV").stat().st_size > (raw / "C0001.MP4").stat().st_size
    args = SimpleNamespace(input=str(raw), angle2=None, audio=None, title=None)
    main, b, *_ = engine.resolve_inputs(args)
    assert main.name == "C0001.MP4" and b.name == "IMG_0042.MOV", (main, b)
    print("the Sony is camera A and the iPhone camera B, whatever their sizes: ok")

    # 3. from the card: this recording's clips are copied in, the card is left alone
    vol = tmp / "Volumes" / "Untitled"
    clipdir = vol / card.CLIP_DIR
    clipdir.mkdir(parents=True)
    now = dt.datetime.now().astimezone().replace(microsecond=0)
    for name, when in (("C0001", now - dt.timedelta(days=2)), ("C0002", now - dt.timedelta(minutes=20)),
                       ("C0003", now - dt.timedelta(minutes=10))):
        video(clipdir / f"{name}.MP4", 2, brand="XAVC")
        (clipdir / f"{name}M01.XML").write_text(f'<?xml version="1.0"?><NonRealTimeMeta><CreationDate value='
                                                f'"{when.isoformat()}"/><Device manufacturer="Sony" '
                                                f'modelName="ILME-FX30"/></NonRealTimeMeta>')
    before = {p.name: p.stat().st_mtime_ns for p in clipdir.iterdir()}
    raw2 = tmp / "ep2" / "Raw"
    raw2.mkdir(parents=True)
    made = card.bring_in(raw2, log=lambda *a: None, roots=[vol])
    assert sorted(p.name for p in made) == ["CamA C0002.MP4", "CamA C0003.MP4"], made   # the newest session only
    assert {p.name: p.stat().st_mtime_ns for p in clipdir.iterdir()} == before, "the card was changed"
    assert not list(raw2.glob("*.part")), "a half copy was left behind"
    assert card.bring_in(raw2, log=lambda *a: None, roots=[vol]) == [], "copied twice"
    assert media.camera_make(raw2 / "CamA C0002.MP4") == "sony"
    print("the card's newest session is copied in as camera A, once, and the card is unchanged: ok")

    # with another file in Raw, only the clips recorded alongside it come in
    raw3 = tmp / "ep3" / "Raw"
    raw3.mkdir(parents=True)
    video(raw3 / "IMG_0050.MOV", 2, meta={"com.apple.quicktime.make": "Apple",
                                          "creation_time": (now - dt.timedelta(days=2)).isoformat()})
    made = card.bring_in(raw3, log=lambda *a: None, roots=[vol])
    assert [p.name for p in made] == ["CamA C0001.MP4"], made
    # ffmpeg 9 writes a repeated date tag as "date;date": still that date, whatever this computer's time zone
    from clipengine import phones
    real_run = phones.subprocess.run
    class Out: stdout = '{"format": {"duration": "2", "tags": {"creation_time": "2026-01-05T01:30:00.000000Z;2026-01-04T20:30:00-05:00"}}}'
    phones.subprocess.run = lambda *a, **k: Out
    try:
        assert phones._meta(Path("x.mov"))[0] == dt.datetime(2026, 1, 5, 1, 30, tzinfo=dt.timezone.utc), "joined dates not read"
    finally:
        phones.subprocess.run = real_run
    print("with the iPhone's video in Raw, only the card clips recorded with it come in: ok")

    # 4. camera B's colour brought to camera A's (the face is where the test says it is)
    reframe.detect = lambda gray, prev: (0.5, 0.5, 0.5)
    a = video(tmp / "a.mp4", 30, colour="0xB08060")
    b = video(tmp / "b.mp4", 30, colour="0x968060")          # the same face with less red
    look = media.color_match(a, b, 0.0, log=lambda *x: None)
    gains = dict(kv.split("=") for kv in look.split("=", 1)[1].split(":")) if look else {}
    g = {k: float(v) for k, v in gains.items()}
    assert look.startswith("colorchannelmixer") and g["rr"] > g["gg"] and g["rr"] > g["bb"], look
    luma = lambda r, gg, b: 0.299 * r + 0.587 * gg + 0.114 * b
    chroma = [g[k] / luma(g["rr"], g["gg"], g["bb"]) for k in ("rr", "gg", "bb")]
    assert all(abs(c - 1) <= media.MAX_TINT + 0.002 for c in chroma), f"colour moved too far: {look}"
    assert media.color_match(a, a, 0.0, log=lambda *x: None) == "", "matching cameras were changed"
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(b), "-vf", f"{look},scale=8:8", "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    assert 150 < out[0] <= 0xB0 + 6, f"red after matching: {out[0]}"
    # a big colour difference (a coloured light on one camera's side) never tints the whole picture
    c = video(tmp / "c.mp4", 30, colour="0x7080B4")             # B much bluer than A, as with the blue sweater
    big = dict(kv.split("=") for kv in media.color_match(a, c, 0.0, log=lambda *x: None).split("=", 1)[1].split(":"))
    big = {k: float(v) for k, v in big.items()}
    chroma = [big[k] / luma(big["rr"], big["gg"], big["bb"]) for k in ("rr", "gg", "bb")]
    assert all(abs(x - 1) <= media.MAX_TINT + 0.002 for x in chroma), f"tinted the picture: {big}"
    print("camera B's brightness is matched and its colour nudged (never more than 2.5%), and matching cameras "
          "are left alone: ok")

    # 5. a camera set far back is cropped in to podcast framing, centred on the face, never past 4K's detail
    from clipengine import episode
    small = (1920.0, 800.0, 2160 * 0.16)                     # face 16% of a 4K picture's height, as at 7 ft
    zooms = []
    for frame in ("wide", "medium", "tight"):
        cw, ch, x, y = episode.crop_for(frame, small, 3840, 2160)
        assert cw >= 1920 / 1.2, (frame, cw)      # never enlarged more than a fifth
        assert abs((x + cw / 2) - 1920) < 4, f"{frame} crop not centred on the face"
        zooms.append(3840 / cw)
    assert [round(z, 2) for z in zooms] == [1.5, 1.9, 2.3], f"framings don't each look different: {zooms}"
    # the last word is followed by the look after it, never by a left-out word
    last = {"w": "it.", "s": 9.0, "e": 9.4}
    assert episode.end_hold([last], last) == 1.8
    assert episode.end_hold([last], last, 4.0) == 4.0
    assert episode.end_hold([last, {"w": "So", "s": 10.4, "e": 10.6}], last, 4.0) < 0.75
    assert episode.end_hold([last, {"w": "So", "s": 10.4, "e": 10.6}], last) < 0.75
    assert episode.end_hold([last, {"w": "So", "s": 9.45, "e": 9.6}], last) == 0.2
    # something to keep out of the picture: the frame ends above it, and the face stays in the upper half
    face = (1840.0, 830.0, 2160 * 0.13)
    for frame in ("wide", "medium"):
        cw, ch, x, y = episode.crop_for(frame, face, 3840, 2160, [0.64, 0.70, 0.71, 0.78])
        assert y + ch <= 0.70 * 2160 + 2, (frame, y + ch)
        assert face[1] - y <= ch * 0.45, "the face sank in the frame"
    assert episode.crop_for("wide", face, 3840, 2160, [0.64, 0.45, 0.71, 0.5]) == episode.crop_for("wide", face, 3840, 2160), \
        "it can't be framed out: leave the framing as it was"
    assert episode.crop_for("wide", (960.0, 400.0, 1080 * 0.3), 1920, 1080)[:2] == (1920, 1080), "a big face was cropped"
    assert episode.crop_for("wide", (1920.0, 800.0, 0.0), 3840, 2160)[:2] == (3840, 2160), "no face, yet cropped"
    shots = [{"s": i * 8.0, "e": i * 8.0 + 8, "frame": f} for i, f in enumerate(["wide", "medium"] * 4)]
    episode.assign_cameras(shots, 0.0, 999.0)
    cams = "".join(sh["cam"] for sh in shots)
    assert cams == "aabaabaa", cams                    # after 14 s of A, one thought on B, never the first or last
    # a side view that never sees his eyes: a long thought goes back to the main camera at its next cut
    def _run(lens=None, stay=episode.B_SIDE):
        q = [{"s": 0.0, "e": 15.0, "frame": "wide"}]
        q += [{"s": 15.0 + k * 3, "e": 18.0 + k * 3, "frame": "medium", "same": k > 0} for k in range(5)]
        q += [{"s": 30.0, "e": 38.0, "frame": "wide"}, {"s": 38.0, "e": 46.0, "frame": "medium"}]
        episode.assign_cameras(q, 0.0, 999.0, stay, lens)
        return "".join(x["cam"] for x in q)
    assert _run() == "abbaaaaa", _run()
    assert _run(stay=episode.B_STAY) == "abbbbaaa", _run(stay=episode.B_STAY)
    assert _run([(15.0, 46.0)]) == "a" * 8, "lines said to the viewer stay on the lens"
    assert "b" not in _run([(18.0, 30.0)])[2:6]
    q = [{"s": 4.0 * k, "e": 4.0 * k + 4, "frame": "medium"} for k in range(6)]
    episode.assign_cameras(q, 0.0, 999.0, episode.B_SIDE, None, [(8.0, 12.0)])
    assert "".join(x["cam"] for x in q) == "aabaaa", "a line the plan wants from the side is there"
    q = [{"s": 0.0, "e": 5.0, "frame": "wide"}]
    q += [{"s": 5.0 + 4 * k, "e": 9.0 + 4 * k, "frame": "medium", "same": k > 0} for k in range(10)]
    q += [{"s": 45.0, "e": 50.0, "frame": "wide"}]
    episode.assign_cameras(q, 0.0, 999.0, episode.B_SIDE)
    _c = "".join(x["cam"] for x in q)
    assert "b" in _c and max(len(r) for r in _c.split("b")) <= 8, f"one long thought still gets a second angle: {_c}"
    q = [{"s": 0.0, "e": 15.0, "frame": "wide"}, {"s": 15.0, "e": 16.2, "frame": "medium"},
         {"s": 16.2, "e": 24.3, "frame": "medium", "same": True}, {"s": 24.3, "e": 40.0, "frame": "wide"}]
    episode.assign_cameras(q, 0.0, 999.0, episode.B_SIDE)
    assert "".join(x["cam"] for x in q) == "abba", "a short first shot takes the next one with it"
    from clipengine import shorts
    v4k = media.VideoInfo(Path("x.mp4"), 3840, 2160, 30.0, 60.0, True, True)
    far = [(t, (0.5, 0.45, 0.19)) for t in range(0, 60, 2)]           # face 19% of the height, as on the Sony
    win = shorts.window(far, 10, 20, v4k, shorts.BASE_ZOOM, 0.5)
    assert 0.25 <= 0.19 * 2160 / win["h"] <= 0.28, f"short not cropped in: face {0.19 * 2160 / win['h']:.2f}"
    for smp in (far, [(t, (0.5, 0.45, 0.16)) for t in range(0, 60, 2)]):
        # a head beside the badge: the picture slides over just enough, and a head clear of it stays put
        import types
        cam = types.SimpleNamespace(width=1920, height=1080)
        for cx, moves in ((0.55, True), (0.44, False)):
            pts = [(t, (cx, 0.40, 0.36)) for t in range(10, 21)]
            w0 = {"x": 960 - 304, "y": 0, "w": 608, "h": 1080, "fx": (cx * 1920 - 656) / 608, "px": 0.5}
            w1 = shorts.clear_badge(w0, pts, [(10, 20)], cam)
            assert (w1["x"] > w0["x"] + 5) == moves, (cx, w1)
            assert w1["x"] - w0["x"] <= shorts.BADGE_SLIDE * 608 + 1e-6
        # a camera that is already close: the held frame shrinks to what fits, a far one keeps the plan's
        assert shorts.emphasis_room(0.20, 1.14, 0.035) == (1.14, 0.035)
        assert abs(shorts.emphasis_room(0.30, 1.14, 0.035)[0] - 0.33 / 0.30) < 1e-6 and shorts.emphasis_room(0.40, 1.14, 0.035) == (1.0, 0.02)
        a, b = (shorts.window(smp, 10, 20, v4k, z, 0.5)["h"] for z in (shorts.BASE_ZOOM, shorts.EMPH_ZOOM))
        assert 1.1 < a / b < 1.18, f"an emphasis line isn't framed closer: {a} and {b} px high"
    tiny = [(t, (0.5, 0.45, 0.06)) for t in range(0, 60, 2)]           # much too far: enlarged only so much
    small_win = shorts.window(tiny, 10, 20, v4k, shorts.BASE_ZOOM, 0.5)
    assert small_win["h"] * shorts.MAX_ENLARGE >= shorts.H - 4, f"enlarged past the limit: {small_win['h']} px high"
    near = [(t, (0.5, 0.45, 0.30)) for t in range(0, 60, 2)]           # a phone up close: left as it was
    assert shorts.window(near, 10, 20, v4k, shorts.BASE_ZOOM, 0.5)["h"] == 2160
    print("a far camera is cropped to podcast framing (wide 1.5x, medium 1.9x, tight 2.3x on 4K), and camera B comes in "
          "on a new thought, never the first or last: ok")
finally:
    shutil.rmtree(tmp)
print("ALL OK")

# a key line whose pause is held stays close until they speak again; without the hold it ends with the line
from clipengine import episode as _ep2  # noqa: E402
_by = {1: {"s": 1.0, "e": 3.0}}
_wd = [{"w": "me.", "s": 2.5, "e": 3.0}, {"w": "I", "s": 6.4, "e": 6.6}]
assert _ep2.close_through([1], [1], _by, _wd) == [(1.0, 6.0)] and _ep2.close_through([1], [], _by, _wd) == [(1.0, 3.0)]
print("close through the pause: ok")
# the front camera for a blink between two side views stays on the side; a line meant for the lens never does
def _flash(mid, lens=None):
    q = [{"s": a, "e": b, "frame": "wide", "thought": True} for a, b in ((0, 6), (6, 11), (11, 11 + mid), (11 + mid, 18), (18, 24))]
    episode.assign_cameras(q, 0.0, 999.0, episode.B_SIDE, lens, [(6.0, 11.0), (11.0 + mid, 18.0)])
    return "".join(x["cam"] for x in q)
assert _flash(1.4) == "abbba", _flash(1.4)
assert _flash(1.4, [(11.0, 12.4)]) == "ababa", _flash(1.4, [(11.0, 12.4)])
assert _flash(3.5) == "ababa", _flash(3.5)
print("no flash of the front camera between two side views: ok")
