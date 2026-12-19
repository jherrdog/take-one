"""Check Claude's shorts plan before anything renders (seconds, not 20 minutes).

    python -m clipengine.plancheck "<Episode folder>"

For each clip in Clips/moments.json it measures, from the transcript, what the quality gate will
measure later on the finished short:
  * length after the tight jump cuts (sweet spot 20-50 s, rule SH-SWEET-LEN; the gate warns under 15 s)
  * the first word (a warm-up word like "But", "So", "And" costs points; the gate trims it)
  * the hook headline: are its key words said in the first 2 s, or does the headline carry it alone?
  * the ending: is there a natural pause (0.5 s+) after the last word for the end beat, or does he
    run straight into the next line (the short then ends abruptly)?
Exit code 0 = no problems, 1 = something to fix in the plan (the list says what). It never changes files.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .moments import normalize
from .playbook import rule
from .quality import WARMUP
from .shorts import segments

HOOK_STOP = {"a", "an", "the", "to", "of", "my", "i", "is", "for", "and", "what", "did", "me", "it", "has", "one"}


def _bare(w: str) -> str:
    return re.sub(r"[^a-z0-9$']", "", w.lower())


def check_clip(c: dict, words: list[dict], sentences: list[dict]) -> list[tuple[str, str]]:
    """[(level, message)] for one normalized clip. level: ok / warn / fix."""
    out = []
    pieces = c.get("pieces") or [[c["start"], c["end"]]]
    segs = []
    for k, (a, b) in enumerate(pieces):
        segs += segments(words, a, b, set(c.get("drop_sentences") or []), sentences,
                         end_hold=1.0 if k == len(pieces) - 1 else 0.0)
    length = sum(b - a for a, b in segs)
    lo, hi = rule("SH-SWEET-LEN")
    if length < 15:
        out.append(("fix", f"about {length:.0f} s after cuts: too short (aim for {lo}-{hi} s; add the line before or after)"))
    elif length < lo:
        out.append(("warn", f"about {length:.0f} s after cuts: on the short side ({lo}-{hi} s is the sweet spot)"))
    elif length > hi:
        out.append(("warn", f"about {length:.0f} s after cuts: long (keep it under {hi} s)"))
    else:
        out.append(("ok", f"about {length:.0f} s after cuts"))

    kept = [w for w in words if any(a <= (w["s"] + w["e"]) / 2 <= b for a, b in segs)]
    if not kept:
        return out + [("fix", "no words inside this clip")]
    first = _bare(kept[0]["w"])
    if first in WARMUP:
        out.append(("warn", f"opens on the warm-up word \"{kept[0]['w']}\" (the engine trims it; "
                            "better: start the clip on the line after it, or accept the trim)"))

    from .quality import banned_hits
    hits = banned_hits(" ".join(w["w"] for w in kept), c.get("title", ""), c.get("caption", ""), c.get("hook", ""),
                       *(c.get("hashtags") or []))
    if hits:
        out.append(("fix", f"says \"{', '.join(hits)}\": this show never allows that word "
                           "(pick a range without it, or drop that sentence)"))

    if c.get("hook"):
        # time on the short's clock: the first 2 s of kept talk
        t, said = 0.0, set()
        for a, b in segs:
            for w in kept:
                if a <= (w["s"] + w["e"]) / 2 <= b and t + (w["s"] - a) < 2.0:
                    said.add(_bare(w["w"]).replace(",", ""))
            t += b - a
            if t >= 2.0:
                break
        hw = {_bare(x) for x in c["hook"].split()} - HOOK_STOP - {""}
        if hw and not (hw & said):
            out.append(("warn", f"the headline's words ({', '.join(sorted(hw))}) aren't said in the first 2 s: "
                                "start on the line that says them, or write the headline from that first line"))

    last = kept[-1]
    later = [w["s"] for w in words if w["s"] >= last["e"] - 0.02 and w["s"] > last["s"]]
    beat = (min(later) - last["e"]) if later else 9.0
    if beat < 0.35:
        out.append(("warn", f"ends on \"{last['w']}\" and he goes straight on ({beat:.2f} s): the short ends "
                            "abruptly. End one sentence earlier or later, where he pauses"))
    if not re.search(r"[.?!]$", last["w"]):
        out.append(("warn", f"ends mid-sentence (\"{last['w']}\")"))
    return out


def check_batch(clips: list[dict]) -> list[str]:
    """SH-VARIETY: shorts that all share one template read mass-produced (YouTube's "inauthentic content"
    policy, 2025-07-15) and look AI-made. Flags headlines that open the same way and lengths that match."""
    out = []
    if len(clips) < 3:
        return out
    firsts = {}
    for c in clips:
        w = (c.get("hook") or "").split()
        if w:
            firsts.setdefault(_bare(w[0]), []).append(c.get("title") or c["hook"])
    for w, titles in firsts.items():
        if w and len(titles) >= max(3, (len(clips) + 1) // 2):
            out.append(f"{len(titles)} headlines start with \"{w}\": vary how the hooks open")
    lens = [c["end"] - c["start"] for c in clips if c.get("end") and c.get("start") is not None]
    if len(lens) >= 4 and max(lens) - min(lens) < 6:
        out.append(f"every short is {min(lens):.0f}-{max(lens):.0f} s long: let some be shorter or longer, as the moment needs")
    return out


def check_episode(root: Path) -> tuple[int, str]:
    clips_dir = root / "Clips"
    t = json.loads((clips_dir / "transcript.json").read_text())
    m = normalize(json.loads((clips_dir / "moments.json").read_text()), t)
    lines, problems = [f"Plan check: {root.name} ({len(m['clips'])} shorts)", ""], 0
    for i, c in enumerate(m["clips"], 1):
        res = check_clip(c, t["words"], t["sentences"])
        bad = [r for r in res if r[0] != "ok"]
        problems += len(bad)
        lines.append(f"{i}. {c.get('title', '(no title)')}")
        for lvl, msg in res:
            lines.append(f"   {'ok ' if lvl == 'ok' else 'FIX' if lvl == 'fix' else ' ! '} {msg}")
    batch = check_batch(m["clips"])
    if batch:
        lines += ["", "The batch as a whole:"] + [f"    !  {msg}" for msg in batch]
        problems += len(batch)
    lines.append("")
    lines.append("No problems found." if not problems else
                 f"{problems} thing(s) to look at. These are the same things the quality gate scores after rendering.")
    return (1 if problems else 0), "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.plancheck", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", type=Path)
    a = ap.parse_args(argv)
    code, text = check_episode(a.episode.expanduser())
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
