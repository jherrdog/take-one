"""Choose the strongest stand-alone moments for vertical clips, and short
soundbites for the cold-open hook.

Three ways to pick, best first:
  1. A moments.json written by Claude in the project thread (no key needed).
  2. Claude through the API, when this Mac has Claude API access.
  3. A built-in scorer that needs nothing (good, not great).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .media import fmt_tc, parse_tc

from .studio import CURRENT as _STUDIO
from .taste import brief

MIN_LEN, MAX_LEN = 8.0, 60.0                       # a guide only: one whole thought, any length
WEAK_START = {"and", "so", "but", "um", "uh", "because", "or", "which", "that", "then", "like", "yeah", "okay", "right"}
STRONG = re.compile(
    r"\b(never|always|nobody|everyone|secret|truth|mistake|wrong|why|how|what if|imagine|here's|the thing|"
    + "".join(re.escape(w) + "|" for w in _STUDIO.topic_words) +
    r"scared|afraid|honest|"
    r"love|hate|changed|best|worst|first|last|crazy|wild|free|\d+)\b", re.I)


# ---------- shared helpers ----------

def snap(words: list[dict], start: float, end: float) -> tuple[float, float]:
    """Move a cut onto word edges so no word is clipped."""
    inside = [w for w in words if start - 0.01 <= (w["s"] + w["e"]) / 2 <= end + 0.01]
    if not inside:
        return start, end
    s = inside[0]["s"]
    e = inside[-1]["e"]
    prev = [w for w in words if w["e"] <= s]
    nxt = [w for w in words if w["s"] >= e]
    lead = min(0.25, (s - prev[-1]["e"]) / 2) if prev else 0.25
    tail = min(0.45, (nxt[0]["s"] - e) / 2) if nxt else 0.45
    return max(0.0, s - lead), e + tail


def text_between(words: list[dict], s: float, e: float) -> str:
    return " ".join(w["w"] for w in words if w["s"] >= s - 0.01 and w["e"] <= e + 0.01)


def _bare(text: str) -> list[str]:
    return [b for x in text.lower().split() if (b := re.sub(r"[^a-z0-9']", "", x))]


def lines(item, words: list[dict], by_id: dict) -> list[dict]:
    """The words of one plan entry: a sentence id, [first id, last id], or
    {"s": id or [first, last], "from": "first words", "to": "last words"} to use only part of it."""
    ref = item.get("s") if isinstance(item, dict) else item
    a, b = ref if isinstance(ref, list) else (ref, ref)
    ws = words[by_id[int(a)]["w0"]:by_id[int(b)]["w1"] + 1]
    said = [(_bare(w["w"]) or [""])[0] for w in ws]
    if isinstance(item, dict):
        lo, hi = 0, len(ws)
        for key in ("from", "to"):
            want = _bare(item.get(key) or "")
            if not want:
                continue
            at = [i for i in range(lo, hi - len(want) + 1) if said[i:i + len(want)] == want]
            if not at:
                raise ValueError(f"sentence {a}: \"{item[key]}\" isn't in it (it says: {' '.join(w['w'] for w in ws)})")
            if key == "from":
                lo = at[0]
            else:
                hi = at[0] + len(want)
        ws = ws[lo:hi]
    return ws


def story_clip(c: dict, words: list[dict], by_id: dict, floor: float = 0.0) -> dict:
    """A short told as one whole story: its lines in the order they were said, with the asides between them
    taken out. "turn" (sentences where the story turns) and "key" (the line that matters most) become times,
    for the music."""
    pieces, text = [], []
    for item in c["story"]:
        ws = lines(item, words, by_id)
        s, e = snap(words, ws[0]["s"], ws[-1]["e"])
        s = max(s, floor)
        text += [w["w"] for w in ws]
        if pieces and 0 <= s - pieces[-1][1] < 0.05:      # straight on: no cut needed
            pieces[-1][1] = round(e, 3)
        else:
            pieces.append([round(s, 3), round(e, 3)])
    out = {**c, "start": pieces[0][0], "end": pieces[-1][1], "pieces": pieces, "text": " ".join(text),
           "turn_at": [round(lines(t, words, by_id)[0]["s"], 3) for t in c.get("turn") or []]}
    if c.get("key") is not None:
        ws = lines(c["key"], words, by_id)
        out["key_at"] = [round(ws[0]["s"], 3), round(ws[-1]["e"], 3)]
    return out


def normalize(moments: dict, transcript: dict) -> dict:
    """Accept times as seconds, "mm:ss", or sentence ids; snap to words."""
    words, sents = transcript["words"], transcript["sentences"]
    by_id = {s["id"]: s for s in sents}
    floor = transcript["clap"] + 0.25 if "clap" in transcript else 0.0   # never open on the clap

    def resolve(item, key_t, key_s, edge):
        if item.get(key_s) is not None:
            sid = int(str(item[key_s]).lstrip("Ss"))
            return by_id[sid][edge]
        return parse_tc(item[key_t])

    clips = []
    for c in moments.get("clips", []):
        if c.get("story"):
            clips.append(story_clip(c, words, by_id, floor))
            continue
        s = resolve(c, "start", "start_sentence", "s")
        e = resolve(c, "end", "end_sentence", "e")
        s, e = snap(words, s, e)
        s = max(s, floor)
        out = {**c, "start": round(s, 2), "end": round(e, 2), "text": text_between(words, s, e)}
        if c.get("piece_sentences"):     # lines joined from different moments, in this order
            pieces = []
            for a, b in c["piece_sentences"]:
                ps, pe = snap(words, by_id[int(a)]["s"], by_id[int(b)]["e"])
                pieces.append([round(max(ps, floor), 2), round(pe, 2)])
            out["pieces"] = pieces
            out["text"] = " ".join(text_between(words, a, b) for a, b in pieces)
        clips.append(out)
    bites = []
    for b in moments.get("soundbites", []):
        s = resolve(b, "start", "start_sentence", "s")
        e = resolve(b, "end", "end_sentence", "e")
        s, e = snap(words, s, e)
        s = max(s, floor)
        bites.append({**b, "start": round(s, 2), "end": round(e, 2), "text": text_between(words, s, e)})
    return {"picked_by": moments.get("picked_by", "file"), "clips": clips, "soundbites": bites}


# ---------- 2. Claude via the API ----------

PROMPT = ("You are the clip producer for \"" + _STUDIO.show.replace("{", "(").replace("}", ")") + "\", "
          + _STUDIO.about.replace("{", "(").replace("}", ")") + ".\n" + """

Below is the episode transcript, one sentence per line: id, [start-end], text.{markers}

Pick the {n} best STORIES for vertical Shorts/Reels/TikTok. Each one must STAND ALONE: a stranger who has never heard
of the show gets all of it, and it stops their scroll.

How to build one:
- "story" is the list of lines to use, in the order they were said: {{"first": id, "last": id}} for a run of whole
  sentences, plus "from_words" / "to_words" (exact words from that line) to start or stop part-way through it.
- Set-up, turn, landing. In the first ~6 seconds the stranger knows who and what this is about. Go BACK in the
  transcript for the line that sets it up: the famous line is usually the end of a story that started a minute earlier.
- Leave out asides, repeats and false starts between those lines. Never change the order, never join lines from
  different stories, and never let a cut change what the speaker meant.
- The opening line names its subject. Never open on "He said", "It", "That's", "And that game".
- Read the lines aloud in a row. If any line doesn't follow from the one before, add the line it needs or drop it.
- Most land between {min_len:.0f} and {max_len:.0f} seconds: as long as the story needs, no longer.
- It ends on the line that lands, not mid-thought.
""" + "".join(f"- {h}\n".replace("{", "(").replace("}", ")") for h in _STUDIO.raw.get("pick_hints", [])) + """- no two clips overlap

Quality bar (the house rule: keep it him and the show's ethos, human and real, at the standard of the best short-form creators): fewer, better. Leave out any clip that wouldn't stop a stranger's scroll. Skip moments where he looks away from the camera at the start.

For each clip write:
- title: 4 to 6 words, 20 to 40 characters, his words where possible, no clickbait (the post title)
- context: up to 10 plain, true words shown at the top for the first few seconds, telling a stranger where they are ("223 days into posting a video every day"). A fact from the recording, never a teaser, and not a repeat of the first line
- turn: 1-3 sentence ids where the story turns (the music brings something new in there)
- key: the one sentence id that matters most (the music lets go under it and opens up right after)
- ask: honest answers to the host's five questions, one short sentence each. Drop any story that can't answer them:
  stranger (would a stranger get it with no backstory? who and what do they learn, and when), stop (what makes you stop
  scrolling in the first 2 seconds: quote the opening words exactly), repeat (the one line they'd repeat to a friend:
  quote it exactly), music (if it were muted, would you miss it? what does it do and on which line), send (would you
  send this to someone you respect, and why)
- hook: 3 to 7 words for the post and the cover picture (never drawn over the video); it must not just repeat the first line, and never claims more than was said
- mood: the music under it, from what is said: "lift" (hopeful, rising; the default), "tension" (a problem or an open question), "tender" (personal, quiet)
- caption: 1-2 sentences in the host's own voice, plain language
- hashtags: 3-5
- keywords: 3-7 words from the clip to colour in the captions (numbers, the surprising word, the payoff word)
- emphasis: 0-2 sentence ids of the one or two lines that matter most (they get a held, slightly tighter frame)

Also pick {nb} soundbites for a cold open in the "Diary of a CEO" style: single sentences or two, 4 to 12 seconds each, the most quotable, tense or surprising lines in the episode. Order them so they build.

TRANSCRIPT:
{transcript}""")


def claude_pick(transcript: dict, n: int, markers: list[dict], log=print) -> dict | None:
    try:
        import anthropic
        from pydantic import BaseModel
    except ImportError:
        return None

    class Line(BaseModel):
        first: int
        last: int
        from_words: str = ""
        to_words: str = ""

    class Ask(BaseModel):
        stranger: str
        stop: str
        repeat: str
        music: str
        send: str

    class Clip(BaseModel):
        story: list[Line]
        context: str
        turn: list[int]
        key: int
        mood: str
        title: str
        hook: str
        caption: str
        hashtags: list[str]
        keywords: list[str]
        emphasis: list[int]
        ask: Ask
        why: str

    class Bite(BaseModel):
        start_sentence: int
        end_sentence: int
        why: str

    class Picks(BaseModel):
        clips: list[Clip]
        soundbites: list[Bite]

    lines = "\n".join(f"{s['id']} [{fmt_tc(s['s'])}-{fmt_tc(s['e'])}] {s['text']}" for s in transcript["sentences"])
    mk = ""
    if markers:
        mk = "\n\nThe host pressed a 'Good bit' button while recording at: " + ", ".join(
            fmt_tc(m["t"]) for m in markers if m["kind"] == "good") + ". Strongly prefer moments around those times."
    learned = brief()
    prompt = PROMPT.format(n=n, nb=5, min_len=MIN_LEN, max_len=MAX_LEN, transcript=lines, markers=mk)
    if learned:
        prompt += "\n\n" + learned
    try:
        client = anthropic.Anthropic()
        log("  asking Claude to pick the moments")
        resp = client.beta.messages.parse(
            model="claude-opus-5-5",
            max_tokens=16000,
            output_config={"effort": "high"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": prompt}],
            output_format=Picks,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            log("  Claude declined; using the built-in picker")
            return None
        picks = resp.parsed_output.model_dump()
        for c in picks["clips"]:
            c["story"] = [{"s": [x["first"], x["last"]], "from": x["from_words"], "to": x["to_words"]} for x in c["story"]]
        picks["picked_by"] = "claude-api"
        return picks
    except Exception as exc:  # no credentials, offline, etc.
        log(f"  Claude API not available ({type(exc).__name__}); using the built-in picker")
        return None


# ---------- 3. built-in scorer ----------

_DANGLING = {"the", "a", "an", "to", "and", "of", "that", "in", "on", "for", "with", "but", "or", "so", "my",
             "his", "her", "their", "our", "your", "is", "was", "be", "been", "have", "had", "just", "like", "at",
             "i", "we", "he", "she", "they", "it", "this", "even", "then", "by", "from", "as", "able", "going",
             "want", "about", "gonna", "were", "are"}


def short_title(sents: list[dict], max_words: int = 7) -> str:
    """A title that reads as a whole thought: a short sentence, or the opening clause of one, from the
    clip. Never a phrase cut off in the middle."""
    def clean(t: str) -> str:
        return re.sub(r"\s+", " ", t).strip(" ,.;:-")
    options = []
    for k, s in enumerate(sents):
        first = re.split(r"(?<=[,;:])\s+", s["text"])[0]
        for cand in {clean(s["text"]), clean(first)}:
            words = cand.split()
            if 3 <= len(words) <= max_words + 2 and words[0].lower().strip(",.") not in WEAK_START \
                    and words[-1].lower() not in _DANGLING:
                score = (2 * len(STRONG.findall(cand)) + (2 if "?" in s["text"] and cand == clean(s["text"]) else 0)
                         - 0.3 * k + (1 if k == 0 else 0) - (1.5 if len(words) > max_words else 0))
                options.append((score, cand))
    if options:
        return max(options, key=lambda o: o[0])[1]
    words = clean(sents[0]["text"]).split()
    if len(words) <= max_words:
        return " ".join(words)
    cut = words[:max_words]
    while len(cut) > 4 and cut[-1].lower().strip(",.") in {"the", "a", "an", "to", "of", "and", "or", "but", "in",
                                                            "on", "for", "with", "at", "by", "from", "as", "that"}:
        cut.pop()
    return " ".join(cut) + "…"


def heuristic_pick(transcript: dict, n: int, markers: list[dict]) -> dict:
    words, sents = transcript["words"], transcript["sentences"]
    good = [m["t"] for m in markers if m["kind"] == "good"]
    cuts = [m["t"] for m in markers if m["kind"] == "cut"]
    cands = []
    for i, a in enumerate(sents):
        first = a["text"].split()[0].lower().strip(",.") if a["text"].split() else ""
        if first in WEAK_START:
            continue
        for j in range(i, len(sents)):
            b = sents[j]
            dur = b["e"] - a["s"]
            if dur > MAX_LEN:
                break
            if dur < MIN_LEN or not re.search(r"[.?!]$", b["text"]):
                continue
            if any(a["s"] - 2 <= c <= b["e"] + 2 for c in cuts):   # he pressed "Cut this" in here
                continue
            seg = sents[i:j + 1]
            text = " ".join(s["text"] for s in seg)
            ws = words[a["w0"]:b["w1"] + 1]
            nwords = len(ws)
            fillers = sum(1 for w in ws if w["w"].lower().strip(",.") in {"um", "uh", "like"})
            score = 0.0
            score += 2.0 * len(STRONG.findall(a["text"]))          # hook in the opener
            score += 0.4 * len(STRONG.findall(text))
            score += 3.0 if "?" in a["text"] else 0.0
            score += 1.5 if len(a["text"].split()) <= 12 else 0.0   # short, punchy opener
            score += 2.0 * min(1.0, nwords / dur / 2.8)               # energy: words per second
            score -= 4.0 * fillers / max(1, nwords) * 10
            score -= 0.03 * abs(dur - 38)                              # sweet spot ~40 s
            score += sum(6.0 for g in good if a["s"] - 20 <= g <= b["e"] + 5)
            score += 0.5 * sum(w["p"] for w in ws) / max(1, nwords)
            cands.append((score, a["s"], b["e"], i, j))
    cands.sort(reverse=True)
    chosen = []
    for c in cands:
        if all(c[2] <= o[1] - 1 or c[1] >= o[2] + 1 for o in chosen):
            chosen.append(c)
        if len(chosen) == n:
            break
    chosen.sort(key=lambda c: c[1])
    clips = []
    for score, s, e, i, j in chosen:
        opener = sents[i]["text"]
        title = short_title(sents[i:j + 1])
        clips.append({"start_sentence": i, "end_sentence": j, "title": title,
                      "caption": opener, "hashtags": list(_STUDIO.hashtags),
                      "why": f"built-in score {score:.1f}"})
    # soundbites: short, strong single sentences
    bites = []
    for s in sents:
        d = s["e"] - s["s"]
        if 3.5 <= d <= 12 and s["text"].split() and s["text"].split()[0].lower().strip(",.") not in WEAK_START:
            sc = 2.0 * len(STRONG.findall(s["text"])) + (2 if "?" in s["text"] else 0) + (1 if d < 8 else 0)
            sc += sum(4 for g in good if s["s"] - 10 <= g <= s["e"] + 5)
            bites.append((sc, s["id"]))
    bites.sort(reverse=True)
    picked = sorted(b[1] for b in bites[:5])
    return {"picked_by": "built-in", "clips": clips,
            "soundbites": [{"start_sentence": b, "end_sentence": b, "why": "built-in"} for b in picked]}


def pick(transcript: dict, n: int, markers: list[dict], moments_file: Path | None, picker: str, log=print) -> dict:
    if moments_file:
        log(f"  using the moments in {moments_file.name}")
        raw = json.loads(Path(moments_file).read_text())
    else:
        raw = None
        if picker in ("auto", "claude") and (os.environ.get("ANTHROPIC_API_KEY") or picker == "claude"
                                             or Path.home().joinpath(".config/anthropic").exists()):
            raw = claude_pick(transcript, n, markers, log)
        if raw is None:
            log("  picking moments with the built-in scorer")
            raw = heuristic_pick(transcript, n, markers)
    return normalize(raw, transcript)
