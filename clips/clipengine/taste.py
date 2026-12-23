"""The show's taste: what the host taught the editor by picking winners and reacting to clips.

    python -m clipengine.taste                       what's been learned for this show, in plain words
    python -m clipengine.taste --check <file>        check a taste.json before it's put in place
    python -m clipengine.taste --install <file>      check it, then put it in the show's folder (keeps the last one)

One file per show, taste.json, written by the Teach page. The engine looks in this order:
  1. $CLIPENGINE_TASTE    2. the show's folder (studio.json "show_folder")    3. beside studio.json
No file means a neutral start: nothing changes.

    {"version": 1, "show": "My Show", "updated": "2026-12-23T11:00:00Z", "lessons": [
      {"id": "pause", "text": "Leave the pauses in.", "about": "pace", "evidence": "3 of 3 picks",
       "set": {"max_gap": 1.6}}]}

A lesson does two things. Its "text" goes to whoever plans the shorts (brief()). Its "set", if any, fills in
clip settings the plan left open (apply()): a plan made for one clip always wins over the general lesson.
The rules for everyone (clear opening, readable captions, clean sound, endings that land) stay in the quality
gate, which runs after this, so no lesson can switch them off.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from .studio import CURRENT

# every clip setting a lesson may change: a range of numbers, or a list of allowed words
KNOBS: dict[str, tuple] = {
    "music": ("none", "bed"),
    "mood": ("lift", "tension", "tender"),
    "music_db": (-8.0, 5.0),
    "emph_zoom": (1.0, 1.3),
    "push": (0.0, 0.06),
    "cap_chars": (12, 34),
    "cap_min_page": (0.0, 2.0),
    "end_beat": (0.5, 2.5),
    "max_gap": (0.2, 2.0),
}


def find() -> Path | None:
    env = os.environ.get("CLIPENGINE_TASTE")
    if env:                                       # named outright: that file or nothing, never another show's
        return Path(env).expanduser() if Path(env).expanduser().is_file() else None
    for d in (CURRENT.show_folder, CURRENT.root):
        if (d / "taste.json").is_file():
            return d / "taste.json"
    return None


def problems(data) -> list[str]:
    """What's wrong with a taste file, in plain words. Empty list = fine."""
    if not isinstance(data, dict) or not isinstance(data.get("lessons"), list):
        return ["it has no list of lessons"]
    if data.get("version") != 1:
        return [f"version {data.get('version')!r}: this engine reads version 1"]
    bad, seen = [], {}
    for i, x in enumerate(data["lessons"], 1):
        if not isinstance(x, dict) or not str(x.get("text") or "").strip():
            bad.append(f"lesson {i} has no words")
            continue
        for k, v in (x.get("set") or {}).items():
            ok = KNOBS.get(k)
            if ok is None:
                bad.append(f"lesson {i} sets \"{k}\", which isn't a setting lessons can change")
            elif isinstance(ok[0], str):
                if v not in ok:
                    bad.append(f"lesson {i}: {k} must be one of {', '.join(ok)} (got {v!r})")
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or not ok[0] <= v <= ok[1]:
                bad.append(f"lesson {i}: {k} must be {ok[0]} to {ok[1]} (got {v!r})")
            if k in seen and seen[k] != v:
                bad.append(f"two lessons disagree about {k} ({seen[k]!r} and {v!r})")
            seen.setdefault(k, v)
    return bad


def load(path: Path | None = None) -> dict | None:
    """The show's taste, or None when it has none yet. A broken file is said out loud and left out."""
    p = path or find()
    if p is None:
        return None
    try:
        data = json.loads(p.read_text())
        bad = problems(data)
    except (OSError, ValueError) as e:
        bad = [str(e)]
    if bad:
        print(f"  ! the show's taste is NOT being used, {p} has a problem: " + "; ".join(bad[:3]))
        return None
    return data


def apply(clip: dict, taste: dict | None) -> dict:
    """The clip with the show's taste filled in where its plan says nothing. "taste" lists the lessons used."""
    if not taste:
        return clip
    out, used = dict(clip), []
    for x in taste["lessons"]:
        fresh = {k: v for k, v in (x.get("set") or {}).items() if clip.get(k) is None}
        if fresh:
            out.update(fresh)
            used.append(x["text"])
    if used:
        out["taste"] = used
    return out


def brief(taste: dict | None = None) -> str:
    """The lessons as text for whoever plans the shorts ("" when there are none)."""
    taste = taste or load()
    if not taste or not taste["lessons"]:
        return ""
    return "\n".join(["What the host has taught us about their taste (follow it unless it breaks a rule above):"]
                     + [f"- {x['text'].strip()}" + (f" [{x['evidence']}]" if x.get("evidence") else "")
                        for x in taste["lessons"]])


def install(src: Path) -> Path:
    data = json.loads(src.read_text())
    bad = problems(data)
    if bad:
        raise ValueError("; ".join(bad))
    d = CURRENT.show_folder
    d.mkdir(parents=True, exist_ok=True)
    dst = d / "taste.json"
    if dst.exists():
        shutil.copy2(dst, d / "taste-before.json")     # one step back, never a pile of old copies
    tmp = d / "taste.json.new"
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    tmp.replace(dst)
    return dst


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.taste", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", type=Path)
    ap.add_argument("--install", type=Path)
    a = ap.parse_args(argv)
    if a.check or a.install:
        try:
            bad = problems(json.loads((a.check or a.install).read_text()))
            if not bad and a.install:
                print(f"In place: {install(a.install)}")
        except (OSError, ValueError) as e:
            bad = [str(e)]
        for b in bad:
            print("PROBLEM:", b)
        if not bad and a.check:
            print("fine")
        return 1 if bad else 0
    p = find()
    print(f"taste file: {p or '(none yet: a neutral start)'}")
    print(brief() if p else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
