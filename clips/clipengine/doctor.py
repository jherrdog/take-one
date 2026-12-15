"""Health check: is this computer ready to make and post episodes? Says exactly what to fix.

    python -m clipengine.doctor [--json] [--offline]

Checks the studio settings, the video tools (ffmpeg with captions support), the music tools,
the speech model, free disk space, and the posting service: the API key, the profile, and which
social accounts are connected there (and whether any need signing in again). It never posts.
"""
from __future__ import annotations

import argparse
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from .studio import CURRENT as STUDIO

# our publish keys -> the Upload-Post account each one needs
NEEDS = {"youtube": "youtube", "shorts": "youtube", "tiktok": "tiktok", "instagram": "instagram",
         "x": "x", "linkedin": "linkedin", "threads": "threads", "bluesky": "bluesky"}


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return ""


def checks(offline: bool = False) -> list[dict]:
    out: list[dict] = []

    def add(area, name, ok, detail="", fix="", must=True):
        out.append({"area": area, "name": name, "ok": bool(ok), "detail": detail, "fix": fix, "must": must})

    # studio
    bad = STUDIO.check()
    add("studio", "Studio settings", not bad, str(STUDIO.path or "none found"),
        "; ".join(bad) + ". Edit studio.json (see docs/STUDIO-SETTINGS.md)" if bad else "")
    add("studio", "Logo badge", STUDIO.badge_png().is_file(),
        "own logo" if STUDIO.badge and STUDIO.badge.is_file() else "drawn monogram (add \"badge\" for your own logo)",
        must=False)

    # video tools
    ff = shutil.which("ffmpeg")
    conf = _run(["ffmpeg", "-hide_banner", "-buildconf"]) if ff else ""
    filt = _run(["ffmpeg", "-hide_banner", "-filters"]) if ff else ""
    add("tools", "ffmpeg", ff, ff or "missing", "macOS: brew install ffmpeg   Linux: sudo apt install ffmpeg")
    add("tools", "ffmpeg can burn captions (libass)", " ass " in filt or "--enable-libass" in conf,
        "", "install an ffmpeg built with libass (Homebrew's and Ubuntu's are)")
    add("tools", "ffmpeg H.264 encoder (libx264)", "libx264" in conf or "libx264" in _run(["ffmpeg", "-hide_banner", "-encoders"]),
        "", "install an ffmpeg built with libx264")
    add("tools", "ffprobe", shutil.which("ffprobe"), "", "comes with ffmpeg")
    try:
        from . import coldopen
        sf_ok = Path(coldopen.SOUNDFONT).exists()
    except Exception:
        sf_ok = False
    add("tools", "Music: fluidsynth + soundfont", shutil.which("fluidsynth") and sf_ok,
        "scored music for cold opens and beds" if sf_ok else "without it the music is a simpler built-in sound",
        "run ./setup.sh (installs fluidsynth and the MIT-licensed FluidR3 soundfont)", must=False)
    add("tools", "Screen-text reading (tesseract)", shutil.which("tesseract"), "optional, for screen recordings",
        "macOS: brew install tesseract   Linux: sudo apt install tesseract-ocr", must=False)

    # python
    for mod, pip in (("faster_whisper", "faster-whisper"), ("cv2", "opencv-python-headless"), ("numpy", "numpy"),
                     ("PIL", "pillow"), ("mido", "mido")):
        try:
            importlib.import_module(mod)
            ok = True
        except Exception:
            ok = False
        add("python", pip, ok, sys.executable, "run ./setup.sh")
    yunet = Path(__file__).parent / "assets" / "face_detection_yunet_2023mar.onnx"
    add("python", "Face finder model", yunet.exists(), "", "the engine folder is incomplete: download it again")

    # speech model
    import os
    wd = os.environ.get("CLIPENGINE_WHISPER_DIR")
    hub = Path.home() / ".cache" / "huggingface" / "hub"
    cached = sorted(p.name for p in hub.glob("models--*whisper*")) if hub.exists() else []
    add("speech", "Speech model", (wd and Path(wd).exists()) or cached,
        wd or (", ".join(cached) if cached else "not downloaded yet"),
        "run ./setup.sh once with internet (downloads it, ~1.6 GB)", must=False)

    # disk
    folder = STUDIO.show_folder
    probe_dir = folder if folder.exists() else Path.home()
    free = shutil.disk_usage(probe_dir).free / 1e9
    add("disk", "Free space", free >= 60, f"{free:.0f} GB free at {probe_dir}",
        "a one-hour 4K episode needs about 40-60 GB while it's being made", must=free >= 15)
    add("disk", "Episodes folder", True, str(folder) + ("" if folder.exists() else " (made on first run)"), must=False)

    # posting
    from .post import _secret
    key = _secret("UPLOAD_POST_API_KEY", "upload-post.key")
    user = _secret("UPLOAD_POST_USER", "upload-post.user", STUDIO.posting.get("profile") or "")
    add("posting", "Upload-Post API key", key, "found" if key else "missing",
        "make one at app.upload-post.com (API Keys) and save it, one line, in ~/.config/take-one-studio/upload-post.key")
    add("posting", "Upload-Post profile name", user, user or "missing",
        "set posting.profile in studio.json to the profile you made at upload-post.com")
    want = STUDIO.posting.get("publish_to") or []
    if key and user and not offline:
        r = subprocess.run(["curl", "-sS", "--max-time", "20", f"https://api.upload-post.com/api/uploadposts/users/{user}",
                            "-H", f"Authorization: Apikey {key}"], capture_output=True, text=True)
        try:
            prof = json.loads(r.stdout)
        except ValueError:
            prof = {"success": False, "message": (r.stdout or r.stderr)[-200:]}
        if not prof.get("success"):
            add("posting", "Profile found at Upload-Post", False, prof.get("message", "no answer"),
                "check the API key and the profile name")
        else:
            acc = (prof.get("profile") or {}).get("social_accounts") or {}
            for p in want:
                if p == "spotify":
                    add("posting", "Spotify", True, "no upload API: one drag into Spotify for Creators per episode", must=False)
                    continue
                need = NEEDS.get(p)
                a = acc.get(need) if need else None
                connected = isinstance(a, dict) or (bool(a) and a != "")
                reauth = isinstance(a, dict) and a.get("reauth_required")
                name = (a.get("display_name") or a.get("handle") or a.get("username")) if isinstance(a, dict) else ""
                add("posting", f"{p} account", connected and not reauth,
                    ("needs signing in again" if reauth else f"connected{': ' + name if name else ''}") if connected else "not connected",
                    f"connect {need} in Upload-Post (Manage Users > {user})")
            if "instagram" in want:
                fb = acc.get("facebook")
                add("posting", "facebook account (Reels go to the Page too)", bool(fb), "connected" if fb else "not connected",
                    "connect the Facebook Page in Upload-Post, or Instagram-only posts will report a Facebook error",
                    must=False)
    elif offline:
        add("posting", "Connected accounts", True, "skipped (--offline)", must=False)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.doctor", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--offline", action="store_true", help="don't ask the posting service")
    a = ap.parse_args(argv)
    res = checks(a.offline)
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        area = None
        for c in res:
            if c["area"] != area:
                area = c["area"]
                print(f"\n{area.upper()}")
            mark = "ok  " if c["ok"] else ("FIX " if c["must"] else "note")
            print(f"  {mark} {c['name']}" + (f"  ({c['detail']})" if c["detail"] else ""))
            if not c["ok"] and c["fix"]:
                print(f"         -> {c['fix']}")
    bad = [c for c in res if c["must"] and not c["ok"]]
    print(f"\n{'Ready.' if not bad else f'{len(bad)} thing(s) to fix before it just works.'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
