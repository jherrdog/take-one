"""Get a finished episode ready to post everywhere, and stop at the host's approval.

    python -m clipengine.publish "<Episode folder>" [--plan publish-plan.json]

<Episode folder> is the show folder for one episode (Raw/, Clips/, Episode/). This writes
<Episode folder>/Publish/:

    publish.json            everything the Approve screen shows, and what gets posted
    APPROVE AND POST.md     the same, readable
    audio/<title>.mp3       the audio-only podcast master: -16 LUFS, -1 dBTP, 44.1 kHz, tags,
                            cover art and chapters (for podcast apps; Spotify for Creators sends
                            the audio of the video upload to Apple Podcasts and the rest itself)
    approval.json           written by the Approve screen, never by this script

Nothing here posts or uploads anything. Posting happens only after approval.json says so, one
platform at a time, and only the items the host approved.

publish-plan.json (written by Claude in a thread from the transcript; every key optional):
    {"title", "episode": 1, "season": 1, "description" (YouTube), "show_notes" (Spotify/podcast),
     "tags": [...], "clips": {"1": {"title", "caption", "hashtags": [...], "skip": true}, ...},
     "platforms": ["youtube", "spotify", "shorts", "tiktok", "instagram", "x"]}
Missing words are flagged on the Approve screen ("needs words"), never invented here.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
from pathlib import Path

from .media import file_key, probe, text_key

from .brand import COVER, SHOW, HOST, SITE, YOUTUBE, HANDLE, APPROVE_APP, PITCH_URL

# Where each thing goes, and the limits that matter for an upload to go through first time.
PLATFORMS = {
    "youtube":   {"name": "YouTube", "kind": "episode", "title_max": 100, "text_max": 5000, "tags_max": 500},
    "spotify":   {"name": "Spotify (video) + podcast apps", "kind": "episode", "title_max": 200, "text_max": 4000},
    "shorts":    {"name": "YouTube Shorts", "kind": "clip", "max_s": 180, "title_max": 100, "text_max": 5000},
    "tiktok":    {"name": "TikTok", "kind": "clip", "max_s": 600, "text_max": 2200},
    "instagram": {"name": "Instagram Reels (+ Facebook)", "kind": "clip", "max_s": 180, "text_max": 2200,
                  "hashtags_max": 30},
    "x":         {"name": "X", "kind": "clip", "max_s": 140, "text_max": 280},
    # limits below are the platforms' published caps as of late 2026 (check before relying on an edge case)
    "linkedin":  {"name": "LinkedIn", "kind": "clip", "max_s": 600, "text_max": 3000},
    "threads":   {"name": "Threads", "kind": "clip", "max_s": 300, "text_max": 500},
    "bluesky":   {"name": "Bluesky", "kind": "clip", "max_s": 180, "text_max": 300},
}
from .studio import CURRENT as _STUDIO
DEFAULT_PLATFORMS = [p for p in (_STUDIO.posting.get("publish_to") or
                                 ["youtube", "spotify", "shorts", "tiktok", "instagram", "x"]) if p in PLATFORMS]


def _sh(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def safe_name(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "", s).strip() or "Episode"


def hms(t: float) -> str:
    t = int(round(t))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


# ---------- measuring ----------

def loudness(path: Path) -> dict:
    """Integrated loudness (LUFS), true peak (dBTP) and loudness range, from ffmpeg's ebur128."""
    r = _sh(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-vn", "-af", "ebur128=peak=true",
             "-f", "null", "-"])
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    def grab(label):
        m = re.search(label + r":\s+(-?[\d.]+|-inf)", tail)
        return None if not m or m.group(1) == "-inf" else float(m.group(1))
    return {"lufs": grab("I"), "true_peak": grab("Peak"), "lra": grab("LRA")}


def stream_info(path: Path) -> dict:
    r = _sh(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), {})
    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    fmt = d.get("format", {})
    return {"vcodec": v.get("codec_name"), "width": v.get("width"), "height": v.get("height"),
            "fps": round(int(num) / int(den or 1), 3) if int(den or 1) else 0,
            "acodec": a.get("codec_name"), "rate": int(a.get("sample_rate") or 0), "channels": a.get("channels"),
            "seconds": round(float(fmt.get("duration") or 0), 2),
            "mbps": round(int(fmt.get("bit_rate") or 0) / 1e6, 1), "mb": round(int(fmt.get("size") or 0) / 1e6, 1)}


def black_spots(path: Path, min_s: float = 1.0) -> list[float]:
    """Starts of black stretches longer than min_s (a missing shot), checked at low res to stay quick."""
    r = _sh(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-an", "-vf",
             f"scale=320:-2,fps=10,blackdetect=d={min_s}:pix_th=0.08", "-f", "null", "-"])
    return [round(float(x), 1) for x in re.findall(r"black_start:([\d.]+)", r.stderr)]


def silences(path: Path, min_s: float = 3.0) -> list[float]:
    r = _sh(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-vn", "-af",
             f"silencedetect=n=-50dB:d={min_s}", "-f", "null", "-"])
    return [round(float(x), 1) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]


# ---------- the audio-only master ----------

def chapters_from(text: str) -> list[tuple[float, str]]:
    out = []
    for line in text.splitlines():
        m = re.match(r"^(\d+):(\d\d)(?::(\d\d))?\s+(.*)$", line.strip())
        if m:
            a, b, c, name = m.groups()
            out.append(((int(a) * 3600 + int(b) * 60 + int(c)) if c else (int(a) * 60 + int(b)), name.strip()))
    return out


def _esc(v) -> str:
    return re.sub(r"([=;#\\])", r"\\\1", str(v)).replace("\n", " ")


def audio_master(video: Path, out: Path, meta: dict, chapters: list[tuple[float, str]], cover: Path | None) -> dict:
    """Podcast-app master from the finished episode: two-pass loudness to -16 LUFS / -1 dBTP (Apple's
    spec; Spotify and the rest accept it), 44.1 kHz stereo 192 kbps MP3, ID3 tags, cover, chapters."""
    out.parent.mkdir(parents=True, exist_ok=True)
    target = "I=-16:TP=-1.0:LRA=11"
    r = _sh(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-vn",
             "-af", f"loudnorm={target}:print_format=json", "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    af = f"loudnorm={target}"
    if m:
        j = json.loads(m.group(0))
        af += (f":measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}"
               f":measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    total = probe(video).duration
    ffmeta = out.with_suffix(".ffmeta")
    lines = [";FFMETADATA1"] + [f"{k}={_esc(v)}" for k, v in meta.items()]
    for i, (t, name) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else total
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(t * 1000)}", f"END={int(end * 1000)}", f"title={_esc(name)}"]
    ffmeta.write_text("\n".join(lines) + "\n")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(ffmeta)]
    if cover and cover.exists():
        cmd += ["-i", str(cover), "-map", "0:a", "-map", "2:v", "-c:v", "mjpeg", "-disposition:v", "attached_pic",
                "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
    else:
        cmd += ["-map", "0:a"]
    cmd += ["-map_metadata", "1", "-map_chapters", "1", "-af", af + ",aresample=44100", "-ac", "2",
            "-c:a", "libmp3lame", "-b:a", "192k", "-id3v2_version", "3", str(out)]
    r = _sh(cmd)
    ffmeta.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])
    return {"file": str(out), **loudness(out), **{k: v for k, v in stream_info(out).items()
                                                     if k in ("seconds", "mb", "rate", "channels")}}


def clip_export(src: Path, out: Path) -> None:
    """The copy that gets posted: same picture (no re-encode), sound made stereo at -14 LUFS / -1 dBTP
    (what Shorts, TikTok, Reels and X play at), AAC 48 kHz, and the index at the front so uploads
    start playing straight away."""
    out.parent.mkdir(parents=True, exist_ok=True)
    target = "I=-14:TP=-1.5:LRA=11"
    r = _sh(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-vn", "-ac", "2",
             "-af", f"loudnorm={target}:print_format=json", "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    af = f"loudnorm={target}"
    if m:
        j = json.loads(m.group(0))
        af += (f":measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}"
               f":measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    r = _sh(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
             "-ac", "2", "-af", af + ",aresample=48000", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", str(out)])
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


# ---------- finding the pieces ----------

def find_parts(root: Path) -> dict:
    ep_dir = root / "Episode"
    vids = sorted(ep_dir.glob("*.mp4"), key=lambda p: p.stat().st_size, reverse=True) if ep_dir.is_dir() else []
    vids = [v for v in vids if not v.name.startswith(("episode-", "hook-"))]
    video = vids[0] if vids else None
    pick = lambda *names: next((ep_dir / n for n in names if (ep_dir / n).exists()), None)  # noqa: E731
    srt = (video.with_suffix(".srt") if video and video.with_suffix(".srt").exists()
           else next(iter(sorted(ep_dir.glob("*.srt"))), None) if ep_dir.is_dir() else None)
    reports = sorted((root / "Clips").rglob("clips.json"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if (root / "Clips").is_dir() else []
    reports = [r for r in reports if ".work" not in r.parts]
    plans = sorted((root / "Clips").rglob("episode.json"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if (root / "Clips").is_dir() else []
    return {"video": video, "srt": srt, "chapters": pick("episode-chapters.txt"),
            "thumbnail": pick("thumbnail.png", "episode-thumbnail.png", "thumbnail.jpg"),
            "clips_report": reports[0] if reports else None,
            "episode_plan": next((p for p in plans if ".work" not in p.parts), None)}


def _thumb_inputs(parts: dict, plan: dict) -> str:
    """Everything in the plans that decides what the thumbnail looks like."""
    from .thumbnail import words_for
    clips = Path(parts["clips_report"]).parent
    try:
        ep = json.loads((clips / "episode.json").read_text())
    except (OSError, ValueError):
        ep = {}
    src = Path(json.loads(Path(parts["clips_report"]).read_text()).get("source") or "")
    return text_key(plan.get("thumbnail") or words_for(clips), plan.get("thumbnail_at"), plan.get("thumbnail_style"),
                    ep.get("thumbnail_at"), ep.get("thumbnail_mood"), ep.get("thumbnail_face"),
                    file_key(src) if src.is_file() else str(src),
                    *([ep["thumbnail_fill"]] if "thumbnail_fill" in ep else []))      # older thumbnails keep their key


def thumbnail_outdated(root: Path, parts: dict, plan: dict) -> bool:
    """Was this thumbnail made by the engine from a plan that has changed since? One a person put there, or
    changed by hand, is theirs: it is never made again."""
    t = parts["thumbnail"]
    if t is None or parts["clips_report"] is None:
        return False
    try:
        note = json.loads(Path(t).with_name(".thumbnail-from.json").read_text())
        return note["picture"] == _digest(Path(t)) and note["inputs"] != _thumb_inputs(parts, plan)
    except (OSError, ValueError, KeyError):
        return False


def _digest(p: Path) -> str:
    import hashlib
    return hashlib.sha1(p.read_bytes()).hexdigest()


def auto_thumbnail(root: Path, parts: dict, plan: dict, log=print) -> Path | None:
    """No thumbnail yet: make one from the camera video (clipengine.thumbnail)."""
    try:
        from . import thumbnail
        clips = parts["clips_report"].parent
        rep = json.loads(parts["clips_report"].read_text())
        src = Path(rep.get("source") or "")
        if not src.exists():
            return None
        log("making the thumbnail")
        made = thumbnail.make(src, clips, root / "Episode" / "thumbnail.png", plan.get("thumbnail"),
                              plan.get("thumbnail_at"), log, style=plan.get("thumbnail_style") or "story")
        made.with_name(".thumbnail-from.json").write_text(json.dumps({"inputs": _thumb_inputs(parts, plan),
                                                                      "picture": _digest(made)}))
        return made
    except Exception as exc:   # never let the thumbnail stop the kit
        log(f"  (couldn't make a thumbnail: {exc})")
        return None


# ---------- words for each platform ----------

def hashtags(tags: list[str], limit: int | None = None) -> str:
    tags = [t if t.startswith("#") else "#" + re.sub(r"\W", "", t) for t in tags if t]
    return " ".join(tags[:limit] if limit else tags)


def clip_posts(c: dict, n: int, plan: dict, platforms: list[str], yt_title: str) -> dict:
    over = (plan.get("clips") or {}).get(str(n), {})
    title = (over.get("title") or c.get("title") or "").strip()
    cap = (over.get("caption") or c.get("caption") or "").strip()
    tags = over.get("hashtags") or c.get("hashtags") or []
    # before the show is out (publish-plan "prelaunch": true) a clip points at the show, not at an
    # episode nobody can watch yet
    soon = bool(over.get("prelaunch", plan.get("prelaunch")))
    soon_line = f"New show: {SHOW}, launching soon." + (f" Follow {HANDLE}" if HANDLE else "")
    posts = {}
    for p in platforms:
        spec = PLATFORMS[p]
        if spec["kind"] != "clip":
            continue
        issues = []
        if c.get("length", 0) > spec["max_s"]:
            issues.append(f"{c['length']:.0f}s is longer than {spec['name']} allows ({spec['max_s']}s)")
        if p == "shorts":
            more = soon_line if soon else f"Full episode: {yt_title}"
            text = f"{cap}\n\n{more}\n{hashtags(tags)} #Shorts".strip()
            post = {"title": title[:100], "text": text}
        elif p == "x":
            tg = hashtags(tags, 2)
            room = spec["text_max"] - len(tg) - 1
            body = cap if len(cap) <= room else cap[:room - 1].rsplit(" ", 1)[0] + "…"
            post = {"text": f"{body} {tg}".strip()}
        elif p == "instagram":
            more = soon_line if soon else "Full episode: link in bio"
            post = {"text": f"{cap}\n\n{more}\n\n{hashtags(tags, 30)}".strip()}
        elif p in ("threads", "bluesky"):
            tg = hashtags(tags, 2)
            room = spec["text_max"] - len(tg) - 1
            body = cap if len(cap) <= room else cap[:room - 1].rsplit(" ", 1)[0] + "…"
            post = {"text": f"{body} {tg}".strip()}
        elif p == "linkedin":
            more = soon_line if soon else (f"Full episode: {yt_title}" if yt_title else "")
            post = {"text": f"{cap}\n\n{more}\n\n{hashtags(tags, 5)}".strip()}
        else:  # tiktok
            more = f"\n\n{soon_line}\n" if soon else " "
            post = {"text": f"{cap}{more}{hashtags(tags)}".strip()}
        if not cap:
            issues.append("needs words: no caption yet")
        if len(post["text"]) > spec["text_max"]:
            issues.append(f"caption is {len(post['text'])} characters, limit {spec['text_max']}")
        posts[p] = {**post, "issues": issues, "approved": False}
    return {"title": title, "skip": bool(over.get("skip")), "posts": posts}


def episode_posts(plan: dict, ep_plan: dict, chapters_txt: str, platforms: list[str]) -> dict:
    title = (plan.get("title") or ep_plan.get("title") or "").strip()
    chapters = chapters_txt.strip()
    desc = (plan.get("description") or "").strip()
    notes = (plan.get("show_notes") or desc).strip()
    links = "\n".join(x for x in [f"More: {SITE}" if SITE else "",
                                   f"Pitch an app for the show: {SITE}/pitch" if SITE and PITCH_URL else ""] if x)
    out = {}
    if "youtube" in platforms:
        text = "\n\n".join(x for x in [desc, "CHAPTERS\n" + chapters if chapters else "", links] if x)
        issues = [] if desc else ["needs words: no description yet"]
        if len(title) > 100:
            issues.append(f"title is {len(title)} characters, YouTube allows 100")
        if chapters and not chapters.startswith("0:00"):
            issues.append("chapters must start at 0:00 for YouTube to show them")
        tags = plan.get("tags") or []
        if len(",".join(tags)) > 500:
            issues.append("tags are over YouTube's 500 characters")
        out["youtube"] = {"title": title, "text": text, "tags": tags, "made_for_kids": False,
                          "visibility": "public", "altered_content": False, "issues": issues, "approved": False}
    if "spotify" in platforms:
        text = "\n\n".join(x for x in [notes, chapters, links] if x)
        out["spotify"] = {"title": title, "text": text, "episode": plan.get("episode"), "season": plan.get("season", 1),
                          "explicit": False, "issues": [] if notes else ["needs words: no show notes yet"],
                          "approved": False}
    return out


# ---------- the whole kit ----------

def build(root: Path, plan: dict, skip_qa: bool = False, log=print) -> dict:
    parts = find_parts(root)
    if thumbnail_outdated(root, parts, plan):
        log("the thumbnail's plan changed: making it again")
        parts["thumbnail"] = None
    if parts["thumbnail"] is None and parts["clips_report"] is not None:
        parts["thumbnail"] = auto_thumbnail(root, parts, plan, log)
    pub = root / "Publish"
    pub.mkdir(parents=True, exist_ok=True)
    platforms = [p for p in plan.get("platforms", DEFAULT_PLATFORMS) if p in PLATFORMS]
    ep_plan = json.loads(parts["episode_plan"].read_text()) if parts["episode_plan"] else {}
    title = (plan.get("title") or ep_plan.get("title")
             or (parts["video"].stem if parts["video"] else root.name)).strip()
    chapters_txt = parts["chapters"].read_text() if parts["chapters"] else ""
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "", must: bool = True):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "must": must})

    kit = {"episode": title, "folder": str(root), "made": dt.datetime.now().isoformat(timespec="seconds"),
           "status": "waiting for approval", "platforms": {p: PLATFORMS[p]["name"] for p in platforms}}

    # the long-form episode
    video = parts["video"]
    check("Finished episode video", video is not None, str(video.name) if video else "nothing in Episode/ yet")
    try:
        lost = json.loads((root / "Clips" / "episode-made.json").read_text()).get("lost_voice")
    except (OSError, ValueError):
        lost = None
    if lost is not None:
        lost = [x for x in lost if x.get("word", True)]
        check("No words lost in the cuts", not lost,
              "; ".join(f"\"{x['near']}\" ({x['at']:.0f} s into the recording)" for x in lost[:5]) or "none")
    if video:
        info = stream_info(video)
        kit["video"] = {"file": str(video), **info}
        check("Video is H.264, 16:9, 1080p or better",
              info["vcodec"] == "h264" and info["width"] and info["height"] >= 1080
              and abs(info["width"] / info["height"] - 16 / 9) < 0.02, f"{info['vcodec']} {info['width']}x{info['height']}")
        check("Frame rate 24-60", 23.9 <= info["fps"] <= 60.1, f"{info['fps']} fps")
        check("Sound is AAC stereo 48 kHz", info["acodec"] == "aac" and info["channels"] == 2 and info["rate"] >= 44100,
              f"{info['acodec']} {info['channels']} ch {info['rate']} Hz")
        check("Bitrate fits Spotify (35 Mbps max)", info["mbps"] <= 35, f"{info['mbps']} Mbps", must=False)
        if not skip_qa:
            log("checking the episode's loudness, black frames and dead air")
            ld = loudness(video)
            kit["video"].update(ld)
            check("Loudness -14 LUFS (YouTube, Spotify)", ld["lufs"] is not None and abs(ld["lufs"] + 14) <= 1.0,
                  f"{ld['lufs']} LUFS")
            check("No clipping (true peak under -1 dBTP)", ld["true_peak"] is not None and ld["true_peak"] <= -0.9,
                  f"{ld['true_peak']} dBTP")
            bl = black_spots(video)
            check("No black gaps", not bl, ", ".join(hms(t) for t in bl[:6]) or "none")
            si = silences(video)
            check("No dead air over 3 s", not si, ", ".join(hms(t) for t in si[:6]) or "none", must=False)
    check("Subtitles (SRT)", parts["srt"] is not None, parts["srt"].name if parts["srt"] else "missing", must=False)
    check("Chapters", bool(chapters_txt.strip()), f"{len(chapters_from(chapters_txt))} chapters")
    check("Thumbnail", parts["thumbnail"] is not None,
          parts["thumbnail"].name if parts["thumbnail"] else f"make it in {APPROVE_APP} (episode > Publish)")
    meta = Path(parts["thumbnail"]).with_suffix(".json") if parts["thumbnail"] else None
    if meta and meta.exists():          # the story thumbnail measured itself (thumbnail.py check)
        from . import thumbnail as _th
        for c in _th.check(json.loads(meta.read_text())):
            check(c["name"], c["ok"], c["detail"], c["must"])
    kit["subtitles"] = str(parts["srt"]) if parts["srt"] else None
    kit["thumbnail"] = str(parts["thumbnail"]) if parts["thumbnail"] else None
    kit["chapters"] = chapters_txt.strip().splitlines()
    if plan.get("drip_order"):
        kit["drip_order"] = [int(n) for n in plan["drip_order"]]   # the default order to post the shorts
    kit["episode_posts"] = episode_posts({**plan, "title": title}, ep_plan, chapters_txt, platforms)

    # the audio-only podcast
    if video and ("spotify" in platforms):
        log("making the audio-only podcast master")
        meta = {"title": title, "artist": HOST, "album_artist": HOST, "album": SHOW, "genre": "Podcast",
                "date": str(dt.date.today().year), "comment": SITE}
        if plan.get("episode"):
            meta["track"] = plan["episode"]
        mp3_path = pub / "audio" / f"{safe_name(title)}.mp3"
        stamp = mp3_path.with_suffix(".json")
        key = {"video": file_key(video), "mtime": video.stat().st_mtime, "meta": meta, "chapters": chapters_txt,
               "cover": file_key(COVER) if COVER and Path(COVER).is_file() else ""}
        if mp3_path.exists() and stamp.exists() and json.loads(stamp.read_text()).get("key") == key:
            mp3 = json.loads(stamp.read_text())["result"]          # same episode, same words: keep it
        else:
            mp3 = audio_master(video, mp3_path, meta, chapters_from(chapters_txt), COVER)
            stamp.write_text(json.dumps({"key": key, "result": mp3}))
        kit["audio"] = mp3
        check("Podcast audio -16 LUFS, peaks under -1 dBTP",
              mp3["lufs"] is not None and abs(mp3["lufs"] + 16) <= 1.0 and (mp3["true_peak"] or 0) <= -0.9,
              f"{mp3['lufs']} LUFS, {mp3['true_peak']} dBTP")

    # the short clips
    clips = []
    if parts["clips_report"]:
        rep = json.loads(parts["clips_report"].read_text())
        cdir = parts["clips_report"].parent
        for n, c in enumerate(rep.get("clips", []), 1):
            f = cdir / c["file"]
            if not f.exists():
                continue
            entry = {"n": n, "file": str(f), "cover": str(cdir / c["thumbnail"]) if c.get("thumbnail") else None,
                     "length": c.get("length"), "from": hms(c.get("start", 0)),
                     **clip_posts(c, n, plan, platforms, title)}
            ready = pub / "clips" / f.name
            note = pub / "clips" / f".{f.stem}.from"             # which exact short this copy was made from
            if not ready.exists() or not note.exists() or note.read_text() != file_key(f):
                log(f"post-ready copy of clip {n}")
                note.unlink(missing_ok=True)
                clip_export(f, ready)
                note.write_text(file_key(f))
            entry["file"], entry["original"] = str(ready), str(f)
            f = ready
            if not skip_qa:
                info, ld = stream_info(f), loudness(f)
                entry["qa"] = {**info, **ld}
                good = info["width"] == 1080 and info["height"] == 1920 and ld["lufs"] is not None \
                    and abs(ld["lufs"] + 14) <= 1.0 and (ld["true_peak"] or 0) <= -0.9 and info["channels"] == 2
                entry["qa"]["ok"] = good
                if not good:
                    entry.setdefault("issues", []).append(
                        f"{info['width']}x{info['height']}, {ld['lufs']} LUFS (want 1080x1920, -14)")
            clips.append(entry)
    # post-ready copies of shorts no longer made (held back, renamed, left out) go to Leftovers, so an old
    # version can't be picked up and posted by mistake (first studio test: earlier cuts sat in Publish/clips)
    current = {Path(c["file"]).name for c in clips}
    old = [p for p in sorted((pub / "clips").glob("*")) if p.is_file() and p.stem not in {Path(n).stem for n in current}
           and not p.name.startswith(".")] if (pub / "clips").is_dir() else []
    if old:
        keep = pub.parent / "Leftovers" / "Old post-ready shorts"
        keep.mkdir(parents=True, exist_ok=True)
        for p in old:
            shutil.move(str(p), str(keep / p.name))
        log(f"moved {len(old)} old post-ready file(s) to {keep.relative_to(pub.parent)} (not current shorts)")
    check("Short clips", bool(clips), f"{len(clips)} vertical clips" if clips else "none yet (Make clips)")
    from .quality import banned_hits   # studio.json "banned_words": never said, shown or written anywhere
    said = Path(parts["srt"]).read_text(errors="ignore") if parts.get("srt") and Path(parts["srt"]).exists() else ""
    tw = plan.get("thumbnail")
    tw = " ".join(tw.values()) if isinstance(tw, dict) else " ".join(tw) if isinstance(tw, list) else str(tw or "")
    words = [kit.get("episode", ""), said, tw] + [x for p in kit.get("episode_posts", {}).values()
                                              for x in (p.get("title", ""), p.get("text", ""))]
    words += [x for c in clips for x in [c.get("title", "")] + [q.get("text", "") for q in c["posts"].values()]]
    hits = banned_hits(*words)
    check("No banned words", not hits, f"says \"{', '.join(hits)}\": cut it (episode.json drop_sentences) or "
          "change the words" if hits else "clear")
    kit["clips"] = clips
    kit["checks"] = checks
    kit["ready"] = all(c["ok"] for c in checks if c["must"])
    (pub / "publish.json").write_text(json.dumps(kit, indent=1))
    (pub / "APPROVE AND POST.md").write_text(readable(kit))
    log(f"Publish kit: {pub} ({'ready for approval' if kit['ready'] else 'needs fixing first'})")
    return kit


def readable(k: dict) -> str:
    L = [f"# Approve and post: {k['episode']}", "",
         f"Nothing has been posted. Approve in {APPROVE_APP} (Approve & post), then Claude posts only what you approved.", "",
         "## Checks", ""]
    L += [f"- {'OK' if c['ok'] else ('FIX' if c['must'] else 'NOTE')}: {c['name']} ({c['detail']})" for c in k["checks"]]
    for p, post in k.get("episode_posts", {}).items():
        L += ["", f"## {PLATFORMS[p]['name']}", "", f"**Title:** {post['title']}", "", post["text"], ""]
        L += [f"- needs fixing: {i}" for i in post["issues"]]
    if k.get("audio"):
        L += ["", "## Audio podcast", "", f"`{Path(k['audio']['file']).name}`: {k['audio']['lufs']} LUFS, "
              f"{k['audio']['seconds'] / 60:.1f} min, {k['audio']['mb']} MB"]
    for c in k.get("clips", []):
        L += ["", f"## Clip {c['n']}: {c['title']}", "", f"`{Path(c['file']).name}` ({c['length']:.0f}s)", ""]
        for p, post in c["posts"].items():
            L += [f"**{PLATFORMS[p]['name']}:** {post['text']}", ""] + [f"- needs fixing: {i}" for i in post["issues"]]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.publish", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode_folder", help="the episode's show folder (Raw, Clips, Episode)")
    ap.add_argument("--plan", help="publish-plan.json (default: <folder>/Publish/publish-plan.json if there)")
    ap.add_argument("--skip-qa", action="store_true", help="skip the loudness/black/silence checks (quick)")
    a = ap.parse_args(argv)
    root = Path(a.episode_folder).expanduser()
    pf = Path(a.plan) if a.plan else root / "Publish" / "publish-plan.json"
    plan = json.loads(pf.read_text()) if pf.exists() else {}
    kit = build(root, plan, a.skip_qa)
    for c in kit["checks"]:
        print(("  ok   " if c["ok"] else "  FIX  " if c["must"] else "  note ") + f"{c['name']}: {c['detail']}")
    return 0 if kit["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
