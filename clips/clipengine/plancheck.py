"""Check Claude's shorts plan before anything renders (seconds, not 20 minutes).

    python -m clipengine.plancheck "<Episode folder>"

For each clip in Clips/moments.json it measures, from the transcript, what the quality gate will
measure later on the finished short:
  * one thought: one continuous range in recording order (no pieces from different moments, no skipped
    stretch), starting on a whole sentence and ending where the thought ends; any length it needs
  * one layer of writing: no headline box over the captions
  * length after the tight jump cuts (reported; only under 6 s or over 90 s is a problem)
  * the first word (a warm-up word like "But", "So", "And" costs points; the gate trims it)
  * the opener: a story set-up or throat-clearing in the first 3 s, vs a claim/result/number (SH-OPENER)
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
from .playbook import opener_note, rule
from .quality import WARMUP
from .shorts import segments

HOOK_STOP = {"a", "an", "the", "to", "of", "my", "i", "is", "for", "and", "what", "did", "me", "it", "has", "one"}


def _bare(w: str) -> str:
    return re.sub(r"[^a-z0-9$']", "", w.lower())


POINTS_AT = {"he", "she", "him", "they", "them", "he's", "she's", "they're", "they've", "he'd", "she'd", "they'd", "he'll", "they'll"}
NAMES = {"a", "an", "the", "my", "our", "your", "this", "these", "every", "some", "one", "two"}


def names_in(words: list[dict]) -> set[str]:
    """Names, learned from the talk itself: words with a capital in the middle of a sentence, and never without one."""
    low = {_bare(w["w"]) for w in words if w["w"][:1].islower()}
    return {_bare(b["w"]) for a, b in zip(words, words[1:])
            if b["w"][:1].isupper() and not re.search(r"[.?!]$", a["w"])} - low - {"i", "i'm", "i've", "i'll", "i'd", ""}


def points_back(ws: list[str], names: set[str] = frozenset()) -> str | None:
    """The word in a short's first breath that points at somebody or something the viewer hasn't met ("Ask them",
    "He said", "That's exactly how"), or None. A stranger has only what's said from the first word on."""
    i = 0
    while i < len(ws) and _bare(ws[i]) in WARMUP:
        i += 1
    ws = ws[i:i + 4]
    if ws and (_bare(ws[0]) == "that's" or (len(ws) > 1 and _bare(ws[0]) == "that" and _bare(ws[1]) in ("is", "was"))):
        return ws[0]
    for k, w in enumerate(ws):
        if _bare(w) in POINTS_AT:
            return w.strip(".,?!")
        # "Sam points him out": a capital, then a verb that somebody does
        does = k == 0 and w[:1].isupper() and len(ws) > 1 and re.fullmatch(r"[a-z]{3,}[a-z]s", ws[1]) is not None
        if _bare(w) in NAMES or _bare(w) in names or does:
            return None                                # somebody or something is named first
    return None


def check_clip(c: dict, words: list[dict], sentences: list[dict]) -> list[tuple[str, str]]:
    """[(level, message)] for one normalized clip. level: ok / warn / fix."""
    out = []
    pieces = c.get("pieces") or [[c["start"], c["end"]]]
    segs = []
    for k, (a, b) in enumerate(pieces):
        segs += segments(words, a, b, c.get("drop_sentences"), sentences,
                         end_hold=1.0 if k == len(pieces) - 1 else 0.0)
    length = sum(b - a for a, b in segs)
    # one thought (the host, 2026-12-18): start where it gets profound, stop where the thought ends, any length
    if any(b2[0] < a2[1] for a2, b2 in zip(pieces, pieces[1:])):
        out.append(("fix", "its pieces are out of recording order: a short is one thought, in the order it was said"))
    elif any(b2[0] - a2[1] > 3.0 for a2, b2 in zip(pieces, pieces[1:])):
        out.append(("fix", "it skips a stretch of the recording between pieces (reads like a non sequitur): use one "
                           "continuous range, start to end of the thought"))
    if c.get("hook_box"):
        out.append(("fix", "\"hook_box\" draws a headline over the captions (writing on top of writing): remove it; "
                           "the hook is the post's title and the cover's words"))
    if length < 6:
        out.append(("fix", f"about {length:.0f} s after cuts: too short to land a thought (add the sentence it needs)"))
    elif length > 90:
        out.append(("fix", f"about {length:.0f} s after cuts: that's more than one thought (start later or stop "
                           "where the thought ends)"))
    else:
        out.append(("ok", f"about {length:.0f} s after cuts (any length is fine when it's one whole thought)"))

    kept = [w for w in words if any(a <= (w["s"] + w["e"]) / 2 <= b for a, b in segs)]
    if not kept:
        return out + [("fix", "no words inside this clip")]
    first = _bare(kept[0]["w"])
    if first in WARMUP:
        out.append(("warn", f"opens on the warm-up word \"{kept[0]['w']}\" (the engine trims it; "
                            "better: start the clip on the line after it, or accept the trim)"))

    who = points_back([w["w"] for w in kept[:12]], names_in(words))
    if who:
        out.append(("warn", f"opens on \"{who}\", and a stranger can't know who or what that is: start on a line that "
                            "says it"))

    t0 = kept[0]["s"]
    note = opener_note([w["w"] for w in kept if w["s"] - t0 < rule("SH-OPENER")["window"]])
    if note:
        out.append(note)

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
        out.append(("fix", f"ends mid-sentence (\"{last['w']}\"): stop where the thought ends"))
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


REASONS_FROM = 0.5   # past this share of the words, every line left out needs its own reason in the plan
MOST_CUT = 0.25     # share of the talk an episode's plan may leave out before it has to be looked at again


def check_long(plan: dict, sentences: list[dict]) -> list[str]:
    """What an episode's plan leaves out. A long episode keeps the person: their asides, questions and way of
    getting there. Cut false starts, off-camera housekeeping and repeats, not the half that isn't the headline."""
    drop, out = set(plan.get("drop_sentences") or []), []
    long = lambda s: s["e"] - s["s"]
    whole = sum(map(long, sentences))
    gone = [s for s in sentences if s["id"] in drop]
    share = sum(map(long, gone)) / whole if whole else 0
    if share > MOST_CUT:
        out.append(f"the episode leaves out {share:.0%} of what was said ({len(gone)} sentences; aim for {MOST_CUT:.0%} "
                   "at most): put back anything that shows who they are")
    # the name tag comes up in the first seconds: what it says about the host shouldn't be news they give later
    role = [_bare(x) for x in re.split(r"[\s-]+", plan.get("host_role") or "") if _bare(x) not in HOOK_STOP | {""}]
    start = min((s["s"] for s in sentences if s["id"] not in drop), default=0.0)
    for s in sentences:
        if role and s["id"] not in drop and s["s"] > start + 8 and \
                set(role) <= {_bare(x) for x in re.split(r"[\s-]+", s["text"])}:
            out.append(f"the name tag says \"{plan['host_role']}\" before the host does (\"{s['text'].strip()[:80]}\"): "
                       "set \"host_role\": \"\" and let them tell it")
            break
    return out


def unreasoned(plan: dict, sentences: list[dict]) -> list[str]:
    """An episode that leaves out more than half the words isn't made until the plan says why for each line, in
    "cut_reasons": {"6-13": "directions to the editor", "31": "..."}. "It's shorter" or "a reader liked the shorter
    one" is no reason: someone judging from frames and text nearly always does. Shorts are where the punch goes."""
    size = lambda s: s["w1"] - s["w0"] + 1 if "w1" in s else len(s["text"].split())
    drop, said = set(plan.get("drop_sentences") or []), set()
    gone = [s for s in sentences if s["id"] in drop]
    share = sum(map(size, gone)) / max(1, sum(map(size, sentences)))
    if share <= REASONS_FROM:
        return []
    for k, why in (plan.get("cut_reasons") or {}).items():
        a, _, b = str(k).partition("-")
        if str(why).strip():
            said |= set(range(int(a), int(b or a) + 1))
    bare = [str(s["id"]) for s in gone if s["id"] not in said]
    return [f"it leaves out {share:.0%} of the words, and these lines have no reason in \"cut_reasons\": {', '.join(bare)}. "
            "Put them back, or say why each one goes (not that it's shorter)"] if bare else []


# words with nothing in them: leaving these out of the middle of a line changes nothing that was said. ("but" and "no"
# are not among them: they turn a sentence round.)
_NOTHING = re.compile(r"(?:(?:um+|uh+|uhm|er+|yeah|and|so|oh|well|okay|ok|like|it's like|you know|i mean)(?: |$))+")


def nobody_said(kept: list[int], words: list[dict], sentences: list[dict], fine=(), apart=()) -> list[str]:
    """Cuts that change what was said, read word by word. kept: the numbers of the words that play, in playing order.
    A cut is fine from the end of a sentence to the start of one, over an "um", a "yeah, like" or a restarted phrase, or over a
    warm-up ("And", "So") that opens a sentence. Any other cut takes words out of someone's sentence or joins two
    halves, unless `fine` (the plan's "joins_ok") lists the sentence before it. apart: words that open a new shot in
    a teaser. Those are heard as separate lines, so only a cut with both sides broken off counts there."""
    from .shorts import _sentence_end
    from .transcribe import FILLERS
    line = {}
    for s in sentences or []:
        for i in range(s["w0"], s["w1"] + 1):
            line[i] = s["id"]
    bare = lambda a, b: [_bare(w["w"]) for w in words[max(0, a):b]]
    out = []
    for i, j in zip(kept, kept[1:]):
        if j == i + 1 or line.get(i) in set(fine):
            continue
        a, b, n = words[i]["w"], words[j]["w"], j - i - 1
        if n > 0 and (all(x in FILLERS for x in bare(i + 1, j)) or _NOTHING.fullmatch(" ".join(bare(i + 1, j))) or bare(i + 1, j) in (bare(j, j + n), bare(i + 1 - n, i + 1))):
            continue
        k = j                                           # back to where the sentence of the next word starts
        while k > 0 and not _sentence_end(words[k - 1]["w"]) and not re.search(r"[-\u2014\u2026]$", words[k - 1]["w"]):
            k -= 1
        starts = not b[:1].islower() if k == j else all(x in WARMUP or x in FILLERS for x in bare(k, j))
        ends = _sentence_end(a.rstrip("\"'\u201d\u2019)"))
        if (ends or starts) if j in apart else (ends and starts):
            continue
        said = lambda x: " ".join(w["w"] for w in x)
        out.append(f"the cut after sentence {line.get(i, '?')} makes a sentence nobody said: \"...{said(words[max(0, i - 3):i + 1])} "
                   f"{said(words[j:j + 5])}...\". Keep the words between them, move the cut to a sentence's end, or add "
                   f"{line.get(i, '?')} to \"joins_ok\" if it's meant")
    return out


def short_halves(clip: dict, words: list[dict], sentences: list[dict] | None) -> list[str]:
    """nobody_said for one short: whole sentences it drops, and stretches given in seconds."""
    if not sentences or not all("w1" in s for s in sentences):
        return []
    ids = {d for d in clip.get("drop_sentences") or [] if not isinstance(d, (list, tuple))}
    parts = [d for d in clip.get("drop_sentences") or [] if isinstance(d, (list, tuple))]
    gone = {i for s in sentences if s["id"] in ids for i in range(s["w0"], s["w1"] + 1)}
    mid = lambda w: (w["s"] + w["e"]) / 2
    kept = [i for a, b in clip.get("pieces") or [[clip["start"], clip["end"]]] for i, w in enumerate(words)
            if a <= mid(w) <= b and i not in gone and not any(x <= mid(w) <= y for x, y in parts)]
    return nobody_said(kept, words, sentences, clip.get("joins_ok") or ())


def opening_halves(plan: dict, bites: list[dict], tr: dict) -> list[str]:
    """nobody_said for the cold open: inside its lines and from each line to the next."""
    at = {(w["s"], w["w"]): i for i, w in enumerate(tr["words"])}
    kept = [at[(w["s"], w["w"])] for b in bites for w in b["words"]]
    first = {at[(b["words"][0]["s"], b["words"][0]["w"])] for b in bites}
    return nobody_said(kept, tr["words"], tr["sentences"], plan.get("joins_ok") or (), first)


def joined_halves(plan: dict, sentences: list[dict], words: list[dict] | None = None) -> list[str]:
    """Cuts that make a sentence nobody said: the line before a cut breaks off, or the line after it starts in the
    middle. The episode isn't made with one, unless the plan's "joins_ok" lists the sentence before the cut."""
    drop, fine, out = set(plan.get("drop_sentences") or []), set(plan.get("joins_ok") or []), []
    if words and all("w1" in s for s in sentences):
        return nobody_said([i for s in sentences if s["id"] not in drop for i in range(s["w0"], s["w1"] + 1)],
                           words, sentences, fine)
    kept = [(n, s) for n, s in enumerate(sentences) if s["id"] not in drop]
    for (n, a), (m, b) in zip(kept, kept[1:]):
        x, y = a["text"].strip(), b["text"].strip()
        if m == n + 1 or a["id"] in fine or not x or not y:
            continue
        if y[0].islower() or x.rstrip("\"'\u201d\u2019)")[-1:] not in tuple(".?!\u2026"):
            out.append(f"the cut from sentence {a['id']} to {b['id']} makes a sentence nobody said: "
                       f"\"...{' '.join(x.split()[-4:])} {' '.join(y.split()[:5])}...\". Keep the line between them, move "
                       f"the cut to a sentence's end, or add {a['id']} to \"joins_ok\" if it's meant")
    return out


def check_episode(root: Path) -> tuple[int, str]:
    clips_dir = root / "Clips"
    t = json.loads((clips_dir / "transcript.json").read_text())
    m = normalize(json.loads((clips_dir / "moments.json").read_text()), t)
    lines, problems = [f"Plan check: {root.name} ({len(m['clips'])} shorts)", ""], 0
    for i, c in enumerate(m["clips"], 1):
        res = check_clip(c, t["words"], t["sentences"]) + \
            [("fix", m) for m in short_halves(c, t["words"], t["sentences"])]
        bad = [r for r in res if r[0] != "ok"]
        problems += len(bad)
        lines.append(f"{i}. {c.get('title', '(no title)')}")
        for lvl, msg in res:
            lines.append(f"   {'ok ' if lvl == 'ok' else 'FIX' if lvl == 'fix' else ' ! '} {msg}")
    batch = check_batch(m["clips"])
    if batch:
        lines += ["", "The batch as a whole:"] + [f"    !  {msg}" for msg in batch]
        problems += len(batch)
    if (clips_dir / "coldopen.json").exists():
        from .coldopen import resolve_bites
        co = json.loads((clips_dir / "coldopen.json").read_text())
        bad = opening_halves(co, resolve_bites(co.get("bites") or [], t), t)
        if bad:
            lines += ["", "The cold open:"] + [f"   FIX {msg}" for msg in bad]
            problems += len(bad)
    ep = clips_dir / "episode.json"
    if ep.exists():
        plan = json.loads(ep.read_text())
        cut = check_long(plan, t["sentences"])
        halves = joined_halves(plan, t["sentences"], t["words"]) + unreasoned(plan, t["sentences"])
        if cut or halves:
            lines += ["", "The full episode:"] + [f"   FIX {msg}" for msg in halves] + [f"    !  {msg}" for msg in cut]
            problems += len(cut) + len(halves)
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
