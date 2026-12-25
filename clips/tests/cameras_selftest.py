"""Self-test: a Sony camera (FX30) is camera A and an iPhone camera B, Sony clips come in from the memory
card (the card untouched), and camera B's colour is matched to camera A's."""
import datetime as dt
import shutil
import subprocess
import sys
import tempfile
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


tmp = Path(tempfile.mkdtemp())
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
    print("with the iPhone's video in Raw, only the card clips recorded with it come in: ok")

    # 4. camera B's colour brought to camera A's (the face is where the test says it is)
    reframe.detect = lambda gray, prev: (0.5, 0.5, 0.5)
    a = video(tmp / "a.mp4", 30, colour="0xB08060")
    b = video(tmp / "b.mp4", 30, colour="0x968060")          # the same face with less red
    look = media.color_match(a, b, 0.0, log=lambda *x: None)
    gains = dict(kv.split("=") for kv in look.split("=", 1)[1].split(":")) if look else {}
    assert look.startswith("colorchannelmixer") and abs(float(gains["rr"]) - 176 / 150) < 0.04, look
    assert abs(float(gains["gg"]) - 1) < 0.03 and abs(float(gains["bb"]) - 1) < 0.03, look
    assert media.color_match(a, a, 0.0, log=lambda *x: None) == "", "matching cameras were changed"
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(b), "-vf", f"{look},scale=8:8", "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    assert abs(out[0] - 0xB0) <= 6, f"red after matching: {out[0]}"
    print("camera B's colour is brought to camera A's, and cameras that match are left alone: ok")
finally:
    shutil.rmtree(tmp)
print("ALL OK")
