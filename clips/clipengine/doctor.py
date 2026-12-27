"""Health check: is this computer ready to make and post episodes? Says exactly what to fix.

    python -m clipengine.doctor [--episode <folder>] [--json] [--offline] [--quick]

Checks the studio settings, the video tools (ffmpeg with captions support), the music tools,
the speech model, free disk space, Claude (installed and signed in), the version and its automatic
updates, and the posting service: the API key, the profile, and which social accounts are connected
there (and whether any need signing in again). With --episode it also checks that episode's raw files
before the long part starts: which file is camera A, camera B and the mic, that each one opens, isn't
still copying, has sound, its length, size, frame rate and HDR. It never posts and never changes a file.
"""
from __future__ import annotations

import argparse
import importlib
import json
import shutil
import os
import subprocess
import re
import sys
import time
from pathlib import Path

from .studio import CURRENT as STUDIO, PRODUCT, command

# our publish keys -> the Upload-Post account each one needs
NEEDS = {"youtube": "youtube", "shorts": "youtube", "tiktok": "tiktok", "instagram": "instagram",
         "x": "x", "linkedin": "linkedin", "threads": "threads", "bluesky": "bluesky"}


def last_update_failure(data: Path) -> str:
    """If the newest version failed to set up or test here (and nothing has switched in since), say so."""
    try:
        lines = (data / "history.log").read_text().splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        if " now using " in line or " rolled back " in line:
            return ""
        m = re.search(r"^(\S+) \S+\s+update to (\S+): (setup|self-test) failed", line)
        if m:
            return f"version {m[2]} failed its {m[3]} on {m[1]}; still on the version you have"
    return ""

def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return ""


def checks(offline: bool = False, quick: bool = False, episode: Path | None = None) -> list[dict]:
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
    add("tools", "ffmpeg", ff, ff or "missing", "macOS: brew install ffmpeg-full   Linux: sudo apt install ffmpeg")
    add("tools", "ffmpeg can burn captions (libass)", " ass " in filt or "--enable-libass" in conf,
        "", ("macOS: run studio setup (it installs" if PRODUCT else "macOS: brew install ffmpeg-full (it's") +
        " Homebrew's ffmpeg-full; the plain ffmpeg has no captions)   Linux: sudo apt install ffmpeg")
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
        "run: studio setup (installs fluidsynth and the MIT-licensed FluidR3 soundfont)", must=False)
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
        add("python", pip, ok, sys.executable, "run: studio setup")
    yunet = Path(__file__).parent / "assets" / "face_detection_yunet_2023mar.onnx"
    add("python", "Face finder model", yunet.exists(), "", "the engine folder is incomplete: download it again")

    # speech model
    wd = os.environ.get("CLIPENGINE_WHISPER_DIR")
    hub = Path.home() / ".cache" / "huggingface" / "hub"
    cached = sorted(p.name for p in hub.glob("models--*whisper*")) if hub.exists() else []
    add("speech", "Speech model", (wd and Path(wd).exists()) or cached,
        wd or (", ".join(cached) if cached else "not downloaded yet"),
        "connect to the internet and run: studio setup (downloads it once, ~1.6 GB; or the first episode does)", must=False)

    # disk
    folder = STUDIO.show_folder
    probe_dir = folder if folder.exists() else Path.home()
    free = shutil.disk_usage(probe_dir).free / 1e9
    add("disk", "Free space", free >= 60, f"{free:.0f} GB free at {probe_dir}",
        "a one-hour 4K episode needs about 40-60 GB while it's being made", must=free < 15)
    add("disk", "Episodes folder", True, str(folder) + ("" if folder.exists() else " (made on first run)"), must=False)

    # Claude (writes the plans; the team edits by asking it)
    if not quick:
        claude = shutil.which("claude") or next((str(p) for p in (Path.home() / ".claude/local/claude",
                                                 Path.home() / ".local/bin/claude") if p.exists()), None)
        add("claude", "Claude Code installed", claude, claude or "not found",
            "install Claude Code: https://claude.com/claude-code (it writes the plans and makes the edits)")
        if claude:
            try:
                st = json.loads(subprocess.run([claude, "auth", "status"], capture_output=True, text=True,
                                               timeout=30).stdout or "{}")
            except (ValueError, OSError, subprocess.SubprocessError):
                st = {}
            signed = bool(st.get("loggedIn")) or bool(os.environ.get("ANTHROPIC_API_KEY"))
            how = st.get("authMethod") or ("API key" if os.environ.get("ANTHROPIC_API_KEY") else "")
            add("claude", "Claude signed in", signed, how if signed else ("not signed in" if st else "couldn't ask Claude Code"),
                "open Terminal and run: claude   then sign in with the studio's Claude account (Pro, Max or Team)")

    from .report import support
    who = support()
    add("studio", "Support contact", who, f"{who[0]} <{who[1]}>: Problem report opens an email to them" if who else
        "none set", "ask whoever set up this studio for their support email, then save it (name on line 1, email "
        "on line 2) in ~/.config/take-one-studio/support", must=False)

    # backups
    from . import backup
    t = max(backup.last() or 0, backup.time_machine() or 0)
    days = (time.time() - t) / 86400 if t else None
    add("backups", "Backed up in the last 7 days", days is not None and days < 7,
        f"last backup {days:.0f} day(s) ago" if days is not None else "never backed up",
        f"plug in a backup drive and run: {command('backup')} --to \"/Volumes/<drive name>\""
        + (" (after that it backs up by itself whenever the drive is plugged in)" if PRODUCT else "")
        + ", or turn on Time Machine", must=False)

    # version and updates (an installed studio)
    app = Path(__file__).resolve().parents[2]
    ver = (app / "VERSION").read_text().strip() if (app / "VERSION").exists() else ""
    if ver and app.parent.name == "versions":
        data = Path.home() / ".config" / "take-one-studio"
        last = 0.0
        try:
            last = float((data / "last-update-check").read_text())
        except (OSError, ValueError):
            pass
        days = (time.time() - last) / 86400 if last else None
        add("updates", "Version", True, ver, must=False)
        add("updates", "Checks for updates by itself", days is not None and days < 3,
            f"last checked {days:.0f} day(s) ago" if days is not None else "never checked yet",
            "make sure this computer is on and online now and then; or run: studio update", must=False)
        failed = last_update_failure(data)
        add("updates", "Newest version sets up here", not failed, failed or "yes",
            f"run: {command('update')} to see why, or send a problem report", must=False)
        bad = (data / "bad-versions").read_text().split() if (data / "bad-versions").exists() else []
        if bad:
            add("updates", "Automatic rollback", True, f"skipped {len(bad)} version(s) that failed here; "
                "support can see this in a problem report", must=False)
        if sys.platform == "darwin":
            agent = Path.home() / "Library/LaunchAgents/com.takeonestudio.autopilot.plist"
            add("updates", "Background helper (finishes interrupted episodes, updates)", agent.exists(),
                "installed" if agent.exists() else "missing", "run the installer again (it only adds what's missing)")

    # posting
    from .post import _secret
    key = _secret("UPLOAD_POST_API_KEY", "upload-post.key")
    user = _secret("UPLOAD_POST_USER", "upload-post.user", STUDIO.posting.get("profile") or "")
    add("posting", "Upload-Post API key", key, "found" if key else "missing",
        "make one at app.upload-post.com (API Keys), then " + ("paste it on the studio page (Check everything) or " if PRODUCT else "")
        + "save it, one line, in ~/.config/take-one-studio/upload-post.key")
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
    if episode:
        out += check_episode(Path(episode))
    return out


def _probe(p: Path) -> dict:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p)],
                           capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 else {"error": (r.stderr or "unreadable").strip()[-200:]}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {"error": str(e)}


def check_episode(ep: Path) -> list[dict]:
    """The raw files of one episode, checked the way the engine will read them."""
    from .run import AUDIO_EXT, VIDEO_EXT
    out: list[dict] = []

    def add(name, ok, detail="", fix="", must=True):
        out.append({"area": f"episode: {ep.name}", "name": name, "ok": bool(ok), "detail": detail, "fix": fix, "must": must})

    raw = ep / "Raw"
    files = sorted(p for p in raw.iterdir() if p.is_file() and not p.name.startswith(".")) if raw.is_dir() else []
    vids = [p for p in files if p.suffix.lower() in VIDEO_EXT]
    auds = [p for p in files if p.suffix.lower() in AUDIO_EXT]
    from . import card
    if card.cards() and not card.has_sony(raw if raw.is_dir() else ep):
        add("Sony memory card", True, "it's in: camera A's clips are copied from it into Raw when you make the "
            "episode (the card isn't changed)", must=False)
        if not vids:
            return out
    if not vids:
        add("Recording in Raw", False, "no video yet" if not files else "no .mov/.mp4/.m4v here: " +
            ", ".join(p.name for p in files[:4]), f"copy the camera file(s) into {raw}")
        return out
    sizes = {p: p.stat().st_size for p in files}
    time.sleep(2)
    moving = [p.name for p in files if p.stat().st_size != sizes[p]]
    add("Files finished copying", not moving, ", ".join(moving) + " still growing" if moving else "",
        "wait until the copy finishes, then check again")

    # what the engine will pick (same rules it uses)
    from .__main__ import resolve_inputs
    try:
        main, angle2, audio, _, _ = resolve_inputs(argparse.Namespace(input=str(raw), angle2=None, audio=None, title=None))
    except SystemExit as e:
        add("Cameras", False, str(e), "name the main camera CamA and the second CamB")
        return out
    from .media import camera_make
    sony = camera_make(main) == "sony"
    named = sony or any(k in main.stem.lower().replace(" ", "").replace("-", "") for k in ("cama", "main", "cam1", "camera1", "acam"))
    add("Camera A (main)", True, main.name + (" (the Sony camera)" if sony else "" if named or len(vids) == 1
                                              else ": picked because it's the biggest file"), must=False)
    if len(vids) > 1 and not named:
        add("Camera names", False, "no file is named CamA", "rename the main camera file CamA.mov and the second CamB.mov "
            "(so the right one is used as the main camera)", must=False)
    if angle2:
        add("Camera B (second angle)", True, angle2.name, must=False)
    if len(vids) > 2:
        add("Extra videos", False, f"{len(vids)} videos: only 2 cameras are used",
            "move anything that isn't camera A or B out of Raw", must=False)
    if len(auds) > 1:
        add("Mic file", False, f"{len(auds)} audio files: " + ", ".join(p.name for p in auds),
            "keep one mic recording in Raw (the mix of everyone); move the others out")
    elif audio:
        add("Mic file", True, audio.name, must=False)
    else:
        add("Mic file", True, "none: the camera's own sound is used (a separate mic sounds much better)", must=False)

    durs = {}
    for p in [main] + ([angle2] if angle2 else []) + ([audio] if audio and len(auds) == 1 else []):
        d = _probe(p)
        if "error" in d:
            add(f"{p.name} opens", False, d["error"], "the file is damaged or incomplete: copy it from the camera again")
            continue
        streams = d.get("streams", [])
        v = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
        a = next((s for s in streams if s.get("codec_type") == "audio"), None)
        dur = float(d.get("format", {}).get("duration") or 0)
        durs[p] = dur
        mins = f"{int(dur // 60)}:{int(dur % 60):02d}"
        if v is None:
            add(f"{p.name}", True, f"audio, {mins}", must=False)
            continue
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        num, _, den = (v.get("avg_frame_rate") or "0/1").partition("/")
        fps = float(num) / float(den or 1) if float(den or 1) else 0
        add(f"{p.name}", dur >= 20, f"{w}x{h}, {fps:.0f} fps, {mins}" + ("" if a else ", NO SOUND"),
            "it's under 20 seconds: is this the right file?")
        if p == main and not a and not audio:
            add("Sound", False, "camera A has no sound and there's no mic file", "add the mic recording to Raw")
        if min(w, h) and min(w, h) < 1080:
            add(f"{p.name} sharpness", False, f"{min(w, h)}p", "record at 1080p or 4K next time (shorts look soft)", must=False)
        if h > w:
            add(f"{p.name} orientation", False, "filmed upright (portrait)",
                "for a podcast, film the cameras sideways (landscape); shorts are cut from it automatically", must=False)
        if v.get("color_transfer") in ("arib-std-b67", "smpte2084"):
            add(f"{p.name} HDR", False, "HDR video", "fine: it's converted automatically (slower). Next time turn HDR "
                "off in the camera (docs/RECORDING.md)", must=False)
    if len(durs) > 1:
        lo, hi = min(durs.values()), max(durs.values())
        add("Cameras and mic cover the same time", hi - lo <= max(60, 0.1 * hi),
            ", ".join(f"{p.name} {int(d // 60)}:{int(d % 60):02d}" for p, d in durs.items()),
            "one started late or stopped early: the engine lines them up by sound, but only the overlap has every angle",
            must=False)
    need_gb = sum(sizes[p] for p in files) / 1e9 * 3 + 3      # working copies ~3x the raw files, plus renders
    free = shutil.disk_usage(ep).free / 1e9
    add("Room to make this episode", free >= need_gb, f"{free:.0f} GB free, about {need_gb:.0f} GB needed (estimate)",
        "free up space on this disk before starting")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.doctor", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--offline", action="store_true", help="don't ask the posting service")
    ap.add_argument("--quick", action="store_true", help="skip the slower checks (Claude sign-in)")
    ap.add_argument("--episode", help="also check this episode's raw files")
    a = ap.parse_args(argv)
    res = checks(a.offline, a.quick, Path(a.episode) if a.episode else None)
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
