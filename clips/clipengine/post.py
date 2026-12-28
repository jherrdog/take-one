"""Post what the host approved, and nothing else, through Upload-Post (upload-post.com).

    python -m clipengine.post "<Episode folder>" [--rehearsal] [--dry-run] [--only youtube,clip2.tiktok]

Reads <Episode>/Publish/approval.json (written by the Approve & post screen). Each approved
item that isn't already in approval.json "posted" goes out once; the result (link or error) is
written back to "posted", so running it again never posts twice.

Run it only after the host says "post it". --rehearsal posts only the YouTube episode, as Private.

The API key is read from $UPLOAD_POST_API_KEY or ~/Library/Application Support/Take One/upload-post.key
or ~/.config/take-one-studio/upload-post.key (one line); the Upload-Post profile name from $UPLOAD_POST_USER or upload-post.user next to it
(default: posting.profile in studio.json). Spotify has no upload API: its item is left for the one manual drag.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import time
from pathlib import Path

API = "https://api.upload-post.com/api"
SUPPORT = Path.home() / "Library" / "Application Support" / "Take One"


def _secret(env: str, name: str, default: str | None = None) -> str | None:
    v = os.environ.get(env)
    if v:
        return v.strip()
    # also where TextEdit tends to save it: one folder up, with .txt added
    cfg = Path.home() / ".config" / "take-one-studio"
    for f in (SUPPORT / name, SUPPORT / (name + ".txt"), SUPPORT.parent / name, SUPPORT.parent / (name + ".txt"),
              cfg / name, cfg / (name + ".txt")):
        if f.exists() and f.read_text().strip():
            return f.read_text().strip()
    return default


def local_tz() -> str:
    try:
        return os.path.realpath("/etc/localtime").split("zoneinfo/")[1]
    except Exception:
        return "UTC"


def form_for(key: str, item: dict, ap: dict, rehearsal: bool) -> tuple[list[str], list[tuple[str, str]], list[tuple[str, Path]]]:
    """(platforms, text fields, file fields) for one approved item."""
    text: list[tuple[str, str]] = []
    files: list[tuple[str, Path]] = []
    if key == "youtube":
        plats = ["youtube"]
        files.append(("video", Path(item["video"])))
        text += [("title", item["title"]), ("youtube_title", item["title"]),
                 ("youtube_description", item["text"]), ("categoryId", "22"),
                 ("privacyStatus", "private" if rehearsal else "public"),
                 ("selfDeclaredMadeForKids", "false"), ("containsSyntheticMedia", "false")]
        text += [("tags[]", t) for t in item.get("tags") or []]
        if item.get("thumbnail") and Path(item["thumbnail"]).exists():
            files.append(("thumbnail", Path(item["thumbnail"])))
        if item.get("subtitles") and Path(item["subtitles"]).exists():
            files.append(("youtube_subtitle_file_0", Path(item["subtitles"])))
            text += [("youtube_subtitle_language_0", "en"), ("youtube_subtitle_name_0", "English")]
        return plats, text, files
    p = item["platform"]
    files.append(("video", Path(item["file"])))
    t = item["text"]
    title = item.get("title") or t.split("\n")[0][:100]
    text.append(("title", title))
    if p == "shorts":
        plats = ["youtube"]
        text += [("youtube_title", title), ("youtube_description", t), ("privacyStatus", "public"),
                 ("selfDeclaredMadeForKids", "false")]
    elif p == "tiktok":
        plats = ["tiktok"]
        text += [("tiktok_title", t), ("privacy_level", "PUBLIC_TO_EVERYONE")]
    elif p == "instagram":   # Reels, also to the Facebook Page
        plats = ["instagram", "facebook"]
        text += [("instagram_description", t), ("media_type", "REELS"), ("share_to_feed", "true"),
                 ("facebook_description", t), ("facebook_media_type", "REELS")]
    elif p == "x":
        plats = ["x"]
        text += [("x_title", t)]
    elif p == "linkedin":
        plats = ["linkedin"]
        text += [("linkedin_title", title), ("linkedin_description", t), ("visibility", "PUBLIC")]
    elif p == "threads":
        plats = ["threads"]
        text += [("threads_title", t)]
    elif p == "bluesky":
        plats = ["bluesky"]
        text += [("bluesky_title", t)]
    else:
        raise SystemExit(f"Unknown platform in approval.json: {p}")
    if item.get("cover") and Path(item["cover"]).exists() and p == "instagram":
        files.append(("cover_image", Path(item["cover"])))
    return plats, text, files


def curl_post(api_key: str, user: str, plats: list[str], text, files, idem: str, sched: str | None,
              dry: bool) -> dict:
    cmd = ["curl", "-sS", "--fail-with-body", "-X", "POST", f"{API}/upload",
           "-H", f"Authorization: Apikey {api_key}", "-H", f"Idempotency-Key: {idem}",
           "--form-string", f"user={user}", "--form-string", "async_upload=true"]
    for p in plats:
        cmd += ["--form-string", f"platform[]={p}"]
    for k, v in text:
        cmd += ["--form-string", f"{k}={v}"]
    if sched:
        cmd += ["--form-string", f"scheduled_date={sched}", "--form-string", f"timezone={local_tz()}"]
    for k, f in files:
        if not f.exists():
            raise SystemExit(f"Missing file for {k}: {f}")
        cmd += ["-F", f"{k}=@{f}"]
    if dry:
        shown = [("Apikey ***" if c.startswith("Authorization") else c) for c in cmd]
        return {"dry_run": True, "platforms": plats, "fields": len(text), "files": [str(f) for _, f in files],
                "cmd_len": len(shown)}
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except Exception:
        return {"success": False, "error": (r.stdout or r.stderr)[-500:]}


def wait_status(api_key: str, request_id: str, limit_s: int = 3600) -> dict:
    t0, last = time.time(), {}
    while time.time() - t0 < limit_s:
        r = subprocess.run(["curl", "-sS", f"{API}/uploadposts/status?request_id={request_id}",
                            "-H", f"Authorization: Apikey {api_key}"], capture_output=True, text=True)
        try:
            last = json.loads(r.stdout)
        except Exception:
            last = {"raw": r.stdout[-300:]}
        done, total = last.get("completed"), last.get("total")
        if last.get("status") in ("completed", "done", "finished") or (done is not None and total and done >= total):
            return last
        time.sleep(20)
    return {**last, "timeout": True}


def links(res: dict) -> dict:
    out = {}
    for plat, r in (res.get("results") or {}).items():
        if isinstance(r, dict):
            out[plat] = r.get("url") or r.get("error") or ("ok" if r.get("success") else "unknown")
    return out


def when_for(key: str, item: dict, ap: dict) -> str | None:
    """When one approved item goes live (local time, "YYYY-MM-DDTHH:MM"), or None for now.
    item "at" wins; then the drip (clips one at a time: approval "drip" = {"start", "every_hours",
    "order": [clip numbers]}); then the approval's single "schedule". A time in the past = now."""
    at = item.get("at")
    drip = ap.get("drip") or {}
    if not at and drip.get("start") and item.get("clip") is not None:
        order = [int(n) for n in drip.get("order") or []]
        n = int(item["clip"])
        rank = order.index(n) if n in order else len(order) + n
        start = dt.datetime.fromisoformat(drip["start"])
        at = (start + dt.timedelta(hours=float(drip.get("every_hours", 24)) * rank)).isoformat(timespec="minutes")
    at = at or ap.get("schedule")
    if at:
        try:
            if dt.datetime.fromisoformat(at) <= dt.datetime.now() + dt.timedelta(minutes=2):
                return None
        except ValueError:
            return None
    return at or None


def relocate(obj, root: Path):
    """Paths in the kit are absolute where it was made (e.g. the cloud). Point any that don't
    exist here at the same file under this episode folder (Episode/, Publish/, Clips/)."""
    if isinstance(obj, dict):
        return {k: relocate(v, root) for k, v in obj.items()}
    if isinstance(obj, list):
        return [relocate(v, root) for v in obj]
    if isinstance(obj, str) and obj.startswith("/") and not Path(obj).exists():
        parts = Path(obj).parts
        for i, part in enumerate(parts):
            if part in ("Episode", "Publish", "Clips") and (root / Path(*parts[i:])).exists():
                return str(root / Path(*parts[i:]))
    return obj


def related_video_note(n: int) -> str:
    return (f"in YouTube Studio > Content, open {'each of the ' + str(n) + ' Shorts' if n > 1 else 'the Short'}, "
            "set Related video to the full episode, Save. It puts a tap-through link under the Short; YouTube "
            "offers no way to set it automatically.")


def main(argv=None) -> int:
    ap_ = argparse.ArgumentParser(prog="clipengine.post", description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    ap_.add_argument("episode_folder")
    ap_.add_argument("--rehearsal", action="store_true", help="only the YouTube episode, as Private")
    ap_.add_argument("--dry-run", action="store_true", help="show what would go out; send nothing")
    ap_.add_argument("--only", help="comma list of approval keys to post (e.g. youtube,clip2.tiktok)")
    a = ap_.parse_args(argv)
    if os.environ.get("CLIPENGINE_POST_DRY"):        # tests and demos: never reaches a platform
        a.dry_run = True
    root = Path(a.episode_folder).expanduser()
    apf = root / "Publish" / "approval.json"
    if not apf.exists():
        raise SystemExit("No approval.json: nothing is approved, so nothing goes out.")
    ap = json.loads(apf.read_text())
    items = relocate(ap.get("items") or {}, root)
    posted = ap.setdefault("posted", {})
    want = set(a.only.split(",")) if a.only else None
    keys = [k for k in items if (not want or k in want) and k not in posted]
    if a.rehearsal:
        keys = [k for k in keys if k == "youtube"]
    api_key = _secret("UPLOAD_POST_API_KEY", "upload-post.key")
    from .studio import CURRENT as studio
    user = _secret("UPLOAD_POST_USER", "upload-post.user", studio.posting.get("profile") or "")
    if not user and not a.dry_run:
        raise SystemExit("No Upload-Post profile: set posting.profile in studio.json (the profile name you made at upload-post.com)")
    if not api_key and not a.dry_run:
        raise SystemExit(f"No Upload-Post API key: put it in {SUPPORT / 'upload-post.key'}")
    report = {}
    for k in keys:
        if k == "spotify":
            report[k] = "manual: drag the episode video into Spotify for Creators (no upload API)"
            continue
        plats, text, files = form_for(k, items[k], ap, a.rehearsal)
        from .quality import banned_hits   # the last guard: words edited on the approval page count too
        hits = banned_hits(*(v for _, v in text))
        if hits:
            report[k] = {"error": f"not posted: its words say \"{', '.join(hits)}\" (studio.json banned_words)"}
            print(f"  NOT posting {k}: its words say \"{', '.join(hits)}\"", flush=True)
            continue
        idem = f"{ap.get('episode_id', 'ep')}-{k}-{'rehearsal' if a.rehearsal else 'live'}"
        print(f"posting {k} -> {', '.join(plats)}", flush=True)
        when = None if a.rehearsal else when_for(k, items[k], ap)
        res = curl_post(api_key or "", user, plats, text, files, idem, when, a.dry_run)
        if a.dry_run:
            report[k] = {**res, "goes_live": when or "now"}
            first = next((v for f, v in text if f in ("title", "description")), "")
            print(f"  would post: {k} to {', '.join(plats)}, {when or 'now'}: "
                  f"{', '.join(Path(f).name for _, f in files)}; words start: \"{first[:70]}\"", flush=True)
            continue
        if res.get("request_id") and not res.get("results"):
            res = wait_status(api_key, res["request_id"])
        entry = {"at": dt.datetime.now().isoformat(timespec="seconds"), "links": links(res),
                 "ok": bool(res.get("success", True)) and not res.get("timeout"),
                 "request_id": res.get("request_id"), "job_id": res.get("job_id"), "scheduled_for": when,
                 "platforms": plats, "rehearsal": a.rehearsal or None,
                 # what each platform answered (post ids, links): what a take-down needs later
                 "results": {p: {x: r.get(x) for x in ("url", "post_id", "id", "video_id", "success", "error")
                                 if isinstance(r, dict) and r.get(x) is not None}
                             for p, r in (res.get("results") or {}).items()}}
        if not res.get("results"):
            entry["raw"] = {x: res.get(x) for x in ("error", "error_code", "message", "status", "timeout") if res.get(x)}
        report[k] = entry
        if not a.rehearsal:       # a rehearsal doesn't count as the real post
            posted[k] = entry
            apf.write_text(json.dumps(ap, indent=1))
    shorts = [k for k in keys if k != "youtube" and (items[k] or {}).get("platform") == "shorts"]
    if shorts and not a.rehearsal:
        # YouTube's "Related video" link under a Short (to the full episode) can only be set in YouTube
        # Studio: there is no API for it (playbook SH-RELATED-VIDEO). Say so plainly, every time.
        report["related_video"] = related_video_note(len(shorts))
        print("\nOne step by hand: " + report["related_video"], flush=True)
    if a.dry_run:
        print(f"\nDry run: {len(keys)} post(s) would go out (listed above). Nothing was sent.")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
