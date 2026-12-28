"""Clip engine: one recording in, vertical clips + cold-open hook + Final Cut timeline out.

    python -m clipengine <take folder or video> [--angle2 side.mov] [options]

See clips/README.md for the plain-English version.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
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


class NeedPhones(SystemExit):
    """A take for an episode, but the phone videos aren't on the Mac yet."""
    def __init__(self, raw: Path):
        super().__init__(3)
        self.raw = raw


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
    kinds = {"good bit": "good", "cut this": "cut"}
    tj = csv_path.parent / "take.json"
    if tj.exists():   # take.json has every marker, with the episode cue's name when there is one
        try:
            ms = json.loads(tj.read_text()).get("markers")
        except (ValueError, OSError):
            ms = None
        if ms is not None:
            out = []
            for m in sorted(ms, key=lambda m: m.get("time", 0)):
                kind = m.get("kind", "note")
                title = (m.get("title") or "").strip()
                label = title or {"good": "Good bit", "cut": "Cut this"}.get(kind, "Marker")
                out.append({"t": float(m["time"]), "label": label, "kind": kind if kind in ("good", "cut") else "note",
                            **({"cue": title} if title else {})})
            return out
    if not csv_path.exists():
        return []
    out = []
    with csv_path.open() as f:
        for row in csv.DictReader(f):
            label = (row.get("type") or "Marker").strip()
            name = (row.get("name") or "").strip()
            out.append({"t": float(row["seconds"]), "label": name or label, "kind": kinds.get(label.lower(), "note"),
                        **({"cue": name} if name else {})})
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
            args.audio_in_sync = bool(cam)       # Take One's mic runs on the same clock as its own camera
            if src.parent.name.lower() == "raw":
                # filming an episode: the cameras are the two phones; Take One has the screen and the mic.
                # The phones beat a Mac camera Take One may also have recorded.
                from . import phones
                cams = phones.find(src, info)
                if not cams and not cam:
                    raise NeedPhones(src.parent)
            else:
                cams = []
            if cams:
                main = cams[0]
                if angle2 is None and len(cams) > 1:
                    angle2 = cams[1]
                args.audio_in_sync = False
                info = {**info, "cameraFile": main.name}   # so it isn't counted again as an extra video
            markers = read_markers(src / "markers.csv")
            if src.parent.name.lower() == "raw":   # "Episode 1 - Title", not "Take 2026-12-09 ..."
                title = title or src.parent.parent.name
            title = title or info.get("title")
            extra = [p for p in src.iterdir() if is_video(p) and p.name not in
                     {info.get("cameraFile"), info.get("screenFile"), "preview.mp4"}]
        else:
            vids = sorted((p for p in src.iterdir() if is_video(p) and not p.name.startswith(".")),
                          key=lambda p: p.stat().st_size, reverse=True)
            if not vids:
                raise SystemExit(f"No videos found in {src}")
            def tag(p):   # "CamA.mov", "camera a.mp4", "A-cam", "cam1": letters and digits only
                return re.sub(r"[^a-z0-9]", "", p.stem.lower())
            named = [p for p in vids if any(k in p.stem.lower() for k in ("main", "front", "cam1", "camera1", "a-cam", "acam"))
                     or any(k in tag(p) for k in ("cama", "cameraa", "acam"))]
            from .media import camera_make
            makes = {p: camera_make(p) for p in vids} if not named else {}
            sony = [p for p in vids if makes.get(p) == "sony"]   # a Sony (FX30, Alpha) is the main camera
            main = named[0] if named else (sony[0] if sony else vids[0])
            extra = [p for p in vids if p != main and not (main in sony and p in sony)]   # not A's other clips
            if len(sony) > 1 and main in sony:
                log(f"  ! camera A has {len(sony)} clips (recording was stopped and started): using the biggest, "
                    f"{main.name}. The others aren't joined in; keep camera A rolling for the whole episode.")
            extra.sort(key=lambda p: makes.get(p) != "apple")   # then the iPhone is camera B
            if audio is None:
                auds = [p for p in src.iterdir() if p.suffix.lower() in AUDIO_EXT]
                audio = auds[0] if len(auds) == 1 else None
        if angle2 is None and extra:
            side = [p for p in extra if any(k in p.stem.lower() for k in ("side", "angle", "cam2", "camera2", "b-cam", "bcam", "wide"))
                    or any(k in re.sub(r"[^a-z0-9]", "", p.stem.lower()) for k in ("camb", "camerab", "bcam"))]
            angle2 = (side or extra)[0]
    else:
        main = src
    return main, angle2, audio, markers, title or main.parent.name if src.is_dir() else (title or main.stem)


def start_after_clap(transcript: dict, tjson: Path, main_path: Path, two_cams: bool, work: Path, log=print) -> dict:
    """Leave the clap (and any "are we rolling?" before it) out of the clips.

    the host claps on camera to start every episode take. When he's filming for an episode (the filming
    viewer's cue log is there) or with two cameras, find the clap and drop the words before it from the
    transcript, so no clip or hook starts with a clap. Saved back, so moments.json ids stay in step.
    """
    if "clap" in transcript:
        return transcript
    try:
        from . import cues
        if not (two_cams or cues.find_for(main_path)):
            return transcript
        t, strength = cues.find_clap(main_path, work, search=90.0)
    except Exception:
        return transcript
    floor = t + 0.25                    # the clap's ring
    before = sum(1 for w in transcript["words"] if w["e"] <= floor)
    if strength < 12 or before > 25:   # not a clap, or not at the start: leave the transcript alone
        return transcript
    words = [dict(w) for w in transcript["words"] if w["e"] > floor]
    for w in words:
        w["s"] = max(w["s"], floor)
    from .transcribe import sentences, write_readable
    dropped = len(transcript["words"]) - len(words)
    transcript = {**transcript, "words": words, "sentences": sentences(words), "clap": round(t, 2)}
    tjson.write_text(json.dumps(transcript, indent=0))
    write_readable(transcript, tjson.with_suffix(".txt"))
    log(f"  clap at {t:.1f}s: clips start after it" + (f" ({dropped} words before it left out)" if dropped else ""))
    return transcript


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
    try:
        main_path, angle2_path, audio_path, markers, title = resolve_inputs(args)
    except NeedPhones as np_:
        log("\nThis take is the Mac side of an episode (screen and mic). The picture is on the two phones,")
        log("and their videos aren't on this Mac yet.\n")
        log("  1. AirDrop both phone videos to this Mac (they land in Downloads; that's fine).")
        log(f"  2. Press Make clips again. Take One finds them and moves them into {np_.raw}.\n")
        return 3
    src_root = Path(args.input).expanduser()
    out = Path(args.out).expanduser() if args.out else (src_root if src_root.is_dir() else src_root.parent) / "Clips"
    work = out / ".work"
    work.mkdir(parents=True, exist_ok=True)

    log(f"Episode: {title}")
    from .media import sdr_copy
    heard = {p.name: p.stat().st_size for p in {Path(main_path), Path(audio_path or main_path)}}     # the recording itself
    main_path = sdr_copy(main_path, work, log)          # HDR camera files: a tone-mapped copy to edit
    if angle2_path:
        angle2_path = sdr_copy(angle2_path, work, log)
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
        else:
            from .media import color_match
            a2_v.look = color_match(main_path, angle2_path, a2_off, log)
    if audio_path and not getattr(args, "audio_in_sync", False) and audio_path.suffix.lower() in AUDIO_EXT | VIDEO_EXT:
        # a separate recorder: line it up the same way
        audio_offset, conf = find_offset(main_path, audio_path, work)
        log(f"  separate audio lined up at {audio_offset:+.3f}s (match strength {conf:.1f})")
        if (src_root / "take.json").exists() and markers:
            # Take One's markers run on the mic's clock: move them onto the camera's
            markers = [{**m, "t": round(m["t"] - audio_offset, 3)} if m.get("from") != "filming viewer" else m
                       for m in markers]

    # the filming viewer's good bits and cuts (Raw/cue-markers.json), lined up by the clap
    try:
        from . import cues
        cf = cues.find_for(main_path)
        take = cues.pick_take(cues.load(cf), video=main_path) if cf else None
        if take and take.get("marks"):
            clap_t, strength = cues.find_clap(main_path, work)
            vm = [{"t": m["t"], "label": {"good": "Good bit", "cut": "Cut this"}.get(m["kind"], "Marker"),
                   "kind": m["kind"] if m["kind"] in ("good", "cut") else "note", "from": "filming viewer"}
                  for m in cues.marks(take, clap_t)]
            markers = sorted(markers + vm, key=lambda m: m["t"])
            log(f"  filming viewer: {len(vm)} marks, clap at {clap_t:.1f}s")
    except Exception as exc:   # never let the cue log stop the clips
        log(f"  (skipped the filming viewer's marks: {exc})")

    # 1. transcript (cached)
    tjson = out / "transcript.json"
    note = out / ".transcript-of.json"
    if tjson.exists() and note.exists() and sorted(json.loads(note.read_text()).values()) != sorted(heard.values()):
        raise SystemExit(f"{tjson} was made from another recording ({', '.join(json.loads(note.read_text()))}), so its words "
                         "don't belong to this one. Use a new folder, or move that transcript away first.")
    if tjson.exists():
        transcript = json.loads(tjson.read_text())
        log("1/4 transcript: already done")
    else:
        log("1/4 transcribing")
        wav = extract_audio(audio_src, work / "speech.wav", 16000, start=max(0, audio_offset))
        from .transcribe import transcribe
        transcript = transcribe(wav, tjson, args.model, log)
        if audio_offset < 0:   # the mic started after the camera: put the words on the camera's clock
            shift = -audio_offset
            for w in transcript["words"]:
                w["s"], w["e"] = round(w["s"] + shift, 3), round(w["e"] + shift, 3)
            for x in transcript["sentences"]:
                x["s"], x["e"] = round(x["s"] + shift, 3), round(x["e"] + shift, 3)
            from .transcribe import write_readable
            tjson.write_text(json.dumps(transcript, indent=0))
            write_readable(transcript, tjson.with_suffix(".txt"))
    note.write_text(json.dumps(heard))
    transcript = start_after_clap(transcript, tjson, main_path, angle2_path is not None, work, log)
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
        done.append({"n": i, **render_clip(i, c, src, words, work, out, log, transcript.get("sentences"))})
    held = [c for c in done if c.get("held_back")]
    done = [c for c in done if not c.get("held_back")]
    if only and (out / "clips.json").exists():   # re-rendering some clips: keep the others in the report
        try:
            old = json.loads((out / "clips.json").read_text()).get("clips") or []
            redone = {c["n"] for c in done}
            keep = [{"n": k, **c} if "n" not in c else c for k, c in enumerate(old, 1)]
            done = sorted([c for c in keep if c["n"] not in redone] + done, key=lambda c: c["n"])
        except Exception as exc:
            log(f"  (couldn't merge with the earlier clips.json: {exc})")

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
              "second_angle_offset": round(a2_off, 3) if a2_v else None,
              "audio": str(audio_path) if audio_path else None, "audio_offset": round(audio_offset, 3),
              "picked_by": picks.get("picked_by"), "clips": done, "held_back": held, "hook": hook,
              "timeline": fx_path.name,
              "minutes": round((time.time() - t_start) / 60, 1)}
    (out / "clips.json").write_text(json.dumps(report, indent=2))
    if not only:     # a short renamed or dropped in the plan: move its old files aside, never delete
        keep = {c.get("file") for c in done} | {c.get("thumbnail") for c in done}
        stale = [p for p in out.glob("clip-[0-9][0-9]-*") if p.suffix in (".mp4", ".jpg") and p.name not in keep]
        if stale:
            dest = out.parent / "Leftovers" / f"old-shorts-{dt.datetime.now():%Y-%m-%d-%H%M}"
            dest.mkdir(parents=True, exist_ok=True)
            for p in stale:
                p.rename(dest / p.name)
            log(f"  moved {len(stale)} old short file(s) to {dest.relative_to(out.parent)}")
    write_post_sheet(out / "POST THESE.md", report)
    if any(c.get("quality") for c in done + held):
        from .quality import write_readme
        write_readme(out, sorted(done + held, key=lambda c: c.get("n", 0)), title)
        log(f"  quality check: {len(done)} ready, {len(held)} held back (see READ ME FIRST.md)")
    log(f"Done in {report['minutes']} min. Everything is in: {out}")
    return 0


def write_post_sheet(path: Path, r: dict) -> None:
    lines = [f"# Clips from: {r['episode']}", "",
             f"{len(r['clips'])} vertical clips for Shorts, Reels and TikTok. Each one has a title and caption ready to paste.", ""]
    for i, c in enumerate(r["clips"], 1):
        tags = " ".join(c.get("hashtags") or [])
        lines += [f"## {i}. {c.get('title', '')}", "",
                  f"File: `{c['file']}` ({c['length']:.0f}s, from {fmt_tc(c['start'])} in the episode)", "",
                  *([f"Quality check: {c['quality']['score']:g}/10 (estimate). See READ ME FIRST.md.", ""]
                    if c.get("quality") else []),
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
