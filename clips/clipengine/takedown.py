"""Take a post back: cancel one that's scheduled, or remove one that's already live.

    python -m clipengine.takedown "<Episode folder>"                 what is out there, and what can be taken back
    python -m clipengine.takedown "<Episode folder>" clip2.tiktok    show what taking it down would do (nothing changes)
    python -m clipengine.takedown "<Episode folder>" clip2.tiktok --yes    do it

Only a person decides this; it never runs by itself. A post that's scheduled and hasn't gone live yet is
cancelled at Upload-Post (nothing ever appears). A live post is deleted through Upload-Post on the platforms
that allow it (YouTube, Facebook, X, LinkedIn, Bluesky and others). Instagram, TikTok and Threads don't
allow deleting through an app: for those it gives the link and the two taps to delete it in the app.
Each take-down is written into approval.json "taken_down", next to "posted".
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

from .post import API, _secret

CAN_UNPUBLISH = {"youtube", "facebook", "x", "linkedin", "pinterest", "bluesky"}
BY_HAND = {"instagram": "open the post in the Instagram app > ••• > Delete",
           "tiktok": "open the video in the TikTok app > ••• (or Share) > Delete",
           "threads": "open the post in Threads > ••• > Delete"}


def _post_id(platform: str, r: dict) -> str | None:
    for k in ("post_id", "id", "video_id"):
        if r.get(k):
            return str(r[k])
    url = r.get("url") or ""
    pats = {"youtube": r"(?:v=|youtu\.be/|shorts/)([\w-]{6,})", "x": r"status/(\d+)",
            "facebook": r"(?:videos|posts|reel)/(\d+)", "linkedin": r"(urn:li:[\w:]+|activity-\d+)",
            "bluesky": r"(at://\S+|post/\w+)"}
    m = re.search(pats.get(platform, r"$^"), url)
    return m.group(1) if m else None


def plan(entry: dict) -> list[dict]:
    """What a take-down of one posted item would do, platform by platform."""
    steps = []
    when = entry.get("scheduled_for")
    future = False
    if when:
        try:
            future = dt.datetime.fromisoformat(when) > dt.datetime.now()
        except ValueError:
            pass
    if entry.get("job_id") and future:
        return [{"how": "cancel", "job_id": entry["job_id"], "what": f"cancel the post scheduled for {when} "
                 "(it never appears anywhere)"}]
    results = entry.get("results") or {p: {"url": u} for p, u in (entry.get("links") or {}).items()}
    for p, r in results.items():
        if p in BY_HAND:
            steps.append({"how": "by hand", "platform": p, "url": r.get("url"),
                          "what": f"{p}: delete it in the app ({BY_HAND[p]})"})
        elif p in CAN_UNPUBLISH and _post_id(p, r):
            steps.append({"how": "unpublish", "platform": p, "post_id": _post_id(p, r), "what": f"{p}: delete the live post"})
        else:
            steps.append({"how": "by hand", "platform": p, "url": r.get("url"),
                          "what": f"{p}: no post id was recorded; delete it on {p} (link: {r.get('url') or 'none'})"})
    return steps


def _call(method: str, url: str, key: str, body: dict | None = None) -> dict:
    cmd = ["curl", "-sS", "-X", method, url, "-H", f"Authorization: Apikey {key}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
    r = subprocess.run(cmd, input=json.dumps(body) if body is not None else "", capture_output=True, text=True,
                       timeout=120)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"success": False, "message": (r.stdout or r.stderr)[-300:]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.takedown", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode_folder")
    ap.add_argument("item", nargs="?")
    ap.add_argument("--yes", action="store_true", help="really do it (without it, nothing changes)")
    a = ap.parse_args(argv)
    apf = Path(a.episode_folder).expanduser() / "Publish" / "approval.json"
    if not apf.exists():
        print("Nothing has been approved or posted for this episode.")
        return 0
    appr = json.loads(apf.read_text())
    posted, gone = appr.get("posted") or {}, appr.setdefault("taken_down", {})
    if not a.item:
        if not posted:
            print("Nothing has been posted for this episode.")
        for k, e in posted.items():
            state = "taken down" if k in gone else ("scheduled for " + e["scheduled_for"] if e.get("scheduled_for") else "live")
            print(f"  {k:22s} {state:28s} " + " ".join(str(v) for v in (e.get("links") or {}).values()))
        return 0
    if a.item not in posted:
        print(f"{a.item} hasn't been posted.")
        return 1
    if a.item in gone:
        print(f"{a.item} was already taken down ({gone[a.item]['at']}).")
        return 0
    steps = plan(posted[a.item])
    print(f"Taking down {a.item} would:")
    for s in steps:
        print("  - " + s["what"])
    if not a.yes:
        print("Nothing changed. Add --yes to do it.")
        return 0
    from .studio import CURRENT as studio
    key = _secret("UPLOAD_POST_API_KEY", "upload-post.key")
    user = _secret("UPLOAD_POST_USER", "upload-post.user", studio.posting.get("profile") or "")
    if not key:
        print("No Upload-Post API key on this computer.")
        return 1
    done = []
    for s in steps:
        if s["how"] == "cancel":
            r = _call("DELETE", f"{API}/uploadposts/schedule/{s['job_id']}", key)
        elif s["how"] == "unpublish":
            r = _call("POST", f"{API}/uploadposts/posts/unpublish", key,
                      {"platform": s["platform"], "user": user, "post_id": s["post_id"]})
        else:
            done.append({**s, "result": "left for a person"})
            continue
        ok = bool(r.get("success"))
        done.append({**s, "result": "done" if ok else f"failed: {r.get('message') or r.get('error')}"})
        print(f"  {'✓' if ok else '✗'} {s['what']}" + ("" if ok else f": {r.get('message') or r.get('error')}"))
    for s in done:
        if s["result"] == "left for a person":
            print(f"  → still to do by hand: {s['what']}" + (f"  {s.get('url')}" if s.get("url") else ""))
    gone[a.item] = {"at": dt.datetime.now().isoformat(timespec="seconds"), "steps": done}
    apf.write_text(json.dumps(appr, indent=1))
    return 0 if all(not s["result"].startswith("failed") for s in done) else 1


if __name__ == "__main__":
    sys.exit(main())
