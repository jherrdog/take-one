"""Clip engine: one recording in, vertical clips + cold-open hook + Final Cut timeline out.

    python -m clipengine <take folder or video> [--angle2 side.mov] [options]

See clips/README.md for the plain-English version.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import time
from pathlib import Path

from . import fcpxml
from .media import extract_audio, fmt_tc, need, probe
from .moments import pick
from .render import Sources, render_clip, render_hook, slug
from .sync import find_offset

VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".avi", ".webm", ".mts", ".hevc"}
AUDIO_EXT = {".wav", ".m4a", ".mp3", ".aif", ".aiff", ".flac", ".caf"}


def log(*a, **k):
    print(*a, **k, flush=True)


def is_video(p: Path) -> bool:
    if p.suffix.lower() in VIDEO_EXT:
        return True
    if p.suffix == "" and p.is_file():          # uploads with no extension
        try:
            return probe(p).has_video
        except Exception:
            return False
    return False


def read_markers(csv_path: Path) -> list[dict]:
    if not csv_path.exists():
        return []
    kinds = {"good bit": "good", "cut this": "cut"}
    out = []
    with csv_path.open() as f:
        for row in csv.DictReader(f):
            label = (row.get("type") or "Marker").strip()
            out.append({"t": float(row["seconds"]), "label": label, "kind": kinds.get(label.lower(), "note")})
    return out


def resolve_inputs(args) -> tuple[Path, Path | None, Path | None, list[dict], str]:
    """Work out main camera, second angle, separate audio, markers and a title."""
    src = Path(args.input).expanduser()
    angle2 = Path(args.angle2).expanduser() if args.angle2 else None
    audio = Path(args.audio).expanduser() if args.audio else None
    markers: list[dict] = []
    title = args.title
    if src.is_dir():
        take_json = src / "take.json"
        if take_json.exists():   # a Take One take folder
            info = json.loads(take_json.read_text())
            cam = info.get("cameraFile")
            main = src / cam if cam else src / info.get("screenFile", "screen.mov")
            if audio is None and info.get("micFile"):
                audio = src / info["micFile"]
            markers = read_markers(src / "markers.csv")
            title = title or info.get("title")
            extra = [p for p in src.iterdir() if is_video(p) and p.name not in
                     {info.get("cameraFile"), info.get("screenFile"), "preview.mp4"}]
        else:
            vids = sorted((p for p in src.iterdir() if is_video(p) and not p.name.startswith(".")),
                          key=lambda p: p.stat().st_size, reverse=True)
            if not vids:
                raise SystemExit(f"No videos found in {src}")
            named = [p for p in vids if any(k in p.stem.lower() for k in ("main", "front", "cam1", "camera1", "a-cam", "acam"))]
            main = named[0] if named else vids[0]
            extra = [p for p in vids if p != main]
            if audio is None:
                auds = [p for p in src.iterdir() if p.suffix.lower() in AUDIO_EXT]
                audio = auds[0] if len(auds) == 1 else None
        if angle2 is None and extra:
            side = [p for p in extra if any(k in p.stem.lower() for k in ("side", "angle", "cam2", "camera2", "b-cam", "bcam", "wide"))]
            angle2 = (side or extra)[0]
    else:
        main = src
    return main, angle2, audio, markers, title or main.parent.name if src.is_dir() else (title or main.stem)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="a Take One take folder, a folder of camera files, or one video")
    ap.add_argument("--angle2", help="second camera video (optional; found automatically in a folder)")
    ap.add_argument("--audio", help="separate audio recording (optional; Take One's mic.wav is used automatically)")
    ap.add_argument("--out", help="where to put the results (default: <input>/Clips)")
    ap.add_argument("--count", type=int, default=4, help="how many clips (default 4)")
    ap.add_argument("--moments", help="a moments.json listing exactly which moments to cut")
    ap.add_argument("--picker", choices=["auto", "claude", "builtin"], default="auto")
    ap.add_argument("--model", default="small.en", help="speech model: small.en (fast), medium.en, large-v3 (best)")
    ap.add_argument("--title", help="episode title")
    ap.add_argument("--transcribe-only", action="store_true", help="stop after the transcript (to pick moments by hand)")
    ap.add_argument("--no-hook", action="store_true")
    ap.add_argument("--only", help="render only these clip numbers, e.g. 1,3")
    args = ap.parse_args(argv)

    need("ffmpeg")
    t_start = time.time()
    main_path, angle2_path, audio_path, markers, title = resolve_inputs(args)
    src_root = Path(args.input).expanduser()
    out = Path(args.out).expanduser() if args.out else (src_root if src_root.is_dir() else src_root.parent) / "Clips"
    work = out / ".work"
    work.mkdir(parents=True, exist_ok=True)

    log(f"Episode: {title}")
    main_v = probe(main_path)
    log(f"  main camera: {main_path.name} ({main_v.width}x{main_v.height}, {main_v.fps:.2f} fps, {fmt_tc(main_v.duration)})")
    audio_src = audio_path or main_path
    audio_offset = 0.0
    if audio_path:
        log(f"  sound from: {audio_path.name}")
    a2_v, a2_off = None, 0.0
    if angle2_path:
        a2_v = probe(angle2_path)
        a2_off, conf = find_offset(main_path, angle2_path, work)
        log(f"  second angle: {angle2_path.name}, lined up at {a2_off:+.3f}s (match strength {conf:.1f})")
        if conf < 4:
            log("  ! weak match between the two cameras; using one camera. (Clap once on camera at the start.)")
            a2_v = None
    if audio_path and audio_path.suffix.lower() in AUDIO_EXT and (src_root / "take.json").exists() is False:
        # a separate recorder: line it up the same way
        audio_offset, conf = find_offset(main_path, audio_path, work)
        log(f"  separate audio lined up at {audio_offset:+.3f}s (match strength {conf:.1f})")

    # 1. transcript (cached)
    tjson = out / "transcript.json"
    if tjson.exists():
        transcript = json.loads(tjson.read_text())
        log("1/4 transcript: already done")
    else:
        log("1/4 transcribing")
        wav = extract_audio(audio_src, work / "speech.wav", 16000, start=max(0, audio_offset))
        from .transcribe import transcribe
        transcript = transcribe(wav, tjson, args.model, log)
    words = transcript["words"]
    if args.transcribe_only:
        log(f"Transcript saved: {tjson.with_suffix('.txt')}")
        return 0

    # 2. moments
    log("2/4 picking moments")
    mfile = Path(args.moments) if args.moments else None
    picks = pick(transcript, args.count, markers, mfile, args.picker, log)
    (out / "moments.json").write_text(json.dumps(picks, indent=2))
    for i, c in enumerate(picks["clips"], 1):
        log(f"  clip {i}: {fmt_tc(c['start'])}-{fmt_tc(c['end'])} ({c['end'] - c['start']:.0f}s) {c.get('title', '')}")

    src = Sources(main=main_v, audio=audio_src, audio_offset=audio_offset, angle2=a2_v, angle2_offset=a2_off, markers=markers)

    # 3. clips
    log("3/4 cutting vertical clips")
    only = {int(x) for x in args.only.split(",")} if args.only else None
    done = []
    for i, c in enumerate(picks["clips"], 1):
        if only and i not in only:
            continue
        log(f"  clip {i}: {c.get('title', '')}")
        done.append(render_clip(i, c, src, words, work, out, log))

    # 4. hook + timeline
    hook = None
    if not args.no_hook and picks.get("soundbites"):
        log("4/4 cold-open hook and Final Cut timeline")
        hook = render_hook(picks["soundbites"], src, words, work, out, log)
    fx = fcpxml.build(title, main_v, a2_v, a2_off, audio_path, hook, out / hook["file"] if hook else None,
                      done, out, picks.get("soundbites", []), markers)
    fx_path = out / f"{slug(title, 60)} - edit.fcpxml"
    fx_path.write_text(fx)

    report = {"episode": title, "made": dt.datetime.now().isoformat(timespec="seconds"),
              "source": str(main_path), "second_angle": str(angle2_path) if a2_v else None,
              "picked_by": picks.get("picked_by"), "clips": done, "hook": hook, "timeline": fx_path.name,
              "minutes": round((time.time() - t_start) / 60, 1)}
    (out / "clips.json").write_text(json.dumps(report, indent=2))
    write_post_sheet(out / "POST THESE.md", report)
    log(f"Done in {report['minutes']} min. Everything is in: {out}")
    return 0


def write_post_sheet(path: Path, r: dict) -> None:
    lines = [f"# Clips from: {r['episode']}", "",
             f"{len(r['clips'])} vertical clips for Shorts, Reels and TikTok. Each one has a title and caption ready to paste.", ""]
    for i, c in enumerate(r["clips"], 1):
        tags = " ".join(c.get("hashtags") or [])
        lines += [f"## {i}. {c.get('title', '')}", "",
                  f"File: `{c['file']}` ({c['length']:.0f}s, from {fmt_tc(c['start'])} in the episode)", "",
                  "**Caption (paste this):**", "", f"{c.get('caption', '')} {tags}".strip(), "",
                  f"> {c.get('text', '')}", ""]
    if r.get("hook"):
        lines += ["## Cold open", "", f"`{r['hook']['file']}` ({r['hook']['length']:.0f}s). It's also at the start of the Final Cut timeline.", ""]
        for b in r["hook"]["soundbites"]:
            lines.append(f"- \"{b['text']}\"")
        lines.append("")
    lines += ["## Final Cut / Resolve", "", f"Double-click `{r['timeline']}`. The hook is first, then the whole episode with every clip marked.", ""]
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
