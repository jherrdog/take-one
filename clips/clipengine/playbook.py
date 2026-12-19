"""The editing playbook: what the study of top podcasts and of YouTube research found, as data + checks.

    python -m clipengine.playbook --rules              every rule, how sure we are, and its source
    python -m clipengine.playbook "<Clips folder>"     check a finished episode (reads episode-made.json)

Each rule has an id (LF-* long form, SH-* shorts), a label A/B/C and a source:
  A = documented (the platform, the show's own team, peer-reviewed research)
  B = credible second-hand report
  C = our own inference: a guess until footage or analytics prove it
The long write-up with every source is in clips/knowledge/. Engine settings that come from a rule cite its id.

The checks never block a render and never change files: they print what a top editor would flag, so Claude
(or Jeremy) can fix the plan. The one automatic fix is fix_chapters(): YouTube shows no chapters at all if the
list breaks its rules, so episode.py always writes a list that follows them.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

RULES: dict[str, dict] = {
    # ---------- long form ----------
    "LF-CHAPTERS": dict(label="A", value={"first": 0, "min_count": 3, "min_len": 10},
                        rule="Chapters start at 0:00, at least 3, each at least 10 s, or YouTube shows none",
                        source="https://support.google.com/youtube/answer/9884579"),
    "LF-COLDOPEN-LEN": dict(label="B", value={"ok": (45, 90), "max": 120},
                            rule="Cold open 45-90 s (DOAC hooks ~60 s, trailers ~90 s, Lex ~36 s); never over 2 min",
                            source="https://www.journalism.co.uk/doacs-anthony-smith-on-creating-podcast-trailers/ ; "
                                   "https://amemotoeditors.beehiiv.com/p/4-ways-the-diary-of-a-ceo-hooks-their-audience"),
    "LF-TALK-BY-2MIN": dict(label="A", value=120,
                            rule="The real conversation starts by about 2:00 (DOAC 2:00; 6 Lex episodes measured "
                                 "0:33-3:33, median ~1:40); the first 30 s is a named YouTube retention metric",
                            source="https://support.google.com/youtube/answer/9314415 ; "
                                   "https://lexfridman.com/andrew-callaghan-transcript/"),
    "LF-CHAPTER-DENSITY": dict(label="A", value={"spacing_max_min": 12, "title_words_max": 6, "from_min": 20},
                               rule="Over 20 min, a chapter every ~6-12 min with short plain topic names (measured: 5 Lex "
                                    "Fridman episodes, 20-24 chapters each, median one per 6.9 min, titles 1-6 words; "
                                    "YouTube calls chapters non-negotiable over 20 min)",
                               source="lexfridman.com transcripts (Jensen Huang, Demis Hassabis 2, Sundar Pichai, "
                                      "Marc Andreessen 2, DeepSeek) read 2026-12-19; "
                                      "https://blog.youtube/creator-and-artist-stories/the-definitive-guide-to-creating-engaging-podcast-content/"),
    "LF-PROMISE": dict(label="A", value=None,
                       rule="The cold open says what the title promises (YouTube: title, thumbnail and first 30 s "
                            "must match)",
                       source="https://support.google.com/youtube/answer/9314415"),
    "LF-PACE-VARY": dict(label="C", value={"min_cv": 0.12},
                         rule="Shot lengths vary like real edits (film ASL became varied, 1/f), never a fixed timer; "
                              "the A part is the film research, applying it to podcasts is ours",
                         source="https://news.cornell.edu/node/271563"),
    "LF-MAX-HOLD": dict(label="C", value=30.0,
                        rule="With two cameras, no single angle held over ~30 s (no podcast shot-length data exists)",
                        source="inference; YouTube podcast guide rates multi-angle as best: "
                               "https://blog.youtube/creator-and-artist-stories/the-definitive-guide-to-creating-engaging-podcast-content/"),
    "LF-ONE-ASK": dict(label="A", value=10,
                       rule="One short subscribe ask (<= 10 s) after the cold open, in his own words, never repeated "
                            "(DOAC 'the only favour I will ever ask')",
                       source="DOAC episode transcripts (podscripts.co)"),
    "LF-NO-SFX-BODY": dict(label="B", value=None,
                           rule="Booms/risers only in the cold open, never on emotional or faith moments, never in the body",
                           source="https://amemotoeditors.beehiiv.com/p/4-ways-the-diary-of-a-ceo-hooks-their-audience"),
    "LF-LOUDNESS": dict(label="B", value={"lufs": -14, "tp": -1},
                        rule="Even loudness, ads/clips match the body; YouTube turns loud audio down but never quiet up",
                        source="https://productionadvice.co.uk/stats-for-nerds/ ; "
                               "https://www.mixonline.com/the-wire/nugen-audio-talks-the-talk-for-popular-podcasts"),
    "LF-TV-SAFE": dict(label="C", value=0.05,
                       rule="Graphics inside a 5% TV-safe margin, readable at 10 ft (700M h/month of podcasts on TVs, A)",
                       source="https://blog.youtube/news-and-events/podcasts-living-room-in-2025/"),
    # ---------- shorts ----------
    "SH-SWEET-LEN": dict(label="B", value=(20, 50),
                         rule="Podcast shorts land best ~20-50 s (Jefferson Fisher aims 45-50 s; OpusClip viral median "
                              "41 s, vendor data); YouTube says no length gets a boost (A)",
                         source="https://nathanbarry.com/how-jefferson-fisher-built-6m-followers-in-40-minutes-a-day-083/ ; "
                                "https://www.opus.pro/blog/anatomy-of-a-viral-tiktok-2026"),
    # The host's own rule (2026-12-18) outranks this study: one whole thought, any length; the engine only
    # reports length and holds back under 6 s or over 90 s. The 20-50 s figure is a guide for the planner.
    "SH-FIRST-SECONDS": dict(label="A", value=3.0,
                             rule="Talking, face visible and the claim stated in the first 3 s (engaged views and "
                                  "'stayed to watch' are decided in the first seconds)",
                             source="https://support.google.com/youtube/answer/12220281 ; Mosseri 2025-03"),
    "SH-VARIETY": dict(label="A", value=None,
                       rule="A batch must not all share one template (YouTube 'inauthentic content' policy, 2025-07-15)",
                       source="https://www.socialmediatoday.com/news/youtube-clarifies-monetization-update-inauthentic-repeated-content/752892/"),
    "SH-OWN-MARK-ONLY": dict(label="A", value=None,
                             rule="Own logo is fine; another app's watermark gets a Reel suppressed",
                             source="https://creators.instagram.com/blog/recommendations-and-originality"),
    "SH-SAFE-ZONES": dict(label="B", value={"right": 162, "bottom": 1440, "top": 288},
                          rule="Keep captions out of the apps' buttons on 1080x1920: right 162 px (like/comment/share "
                               "column), below y=1440 (title, channel, sound line). No app publishes an ORGANIC safe "
                               "zone; YouTube's are third-party measurements (B). The ad zones are stricter: TikTok's own "
                               "file 120 px sides, 300 px right below y=840, bottom 660 px; Meta 14% top, 35% bottom, "
                               "6% sides (A, ads only)",
                          source="https://contentbanks.com/youtube-shorts-safe-zone/ ; "
                                 "https://clear-cortex.com/insights/tiktok-safe-zones ; "
                                 "https://www.facebook.com/business/ads-guide/update/image/instagram-reels"),
    "SH-NO-LOOP-CHASE": dict(label="A", value=None,
                             rule="Loops don't count as engaged views: end on the payoff, don't engineer loops",
                             source="https://support.google.com/youtube/answer/12220281"),
}


def rule(rid: str):
    return RULES[rid]["value"]


# ---------- chapters (automatic fix) ----------

def fix_chapters(items: list[tuple[float, str]]) -> tuple[list[tuple[float, str]], list[str]]:
    """[(seconds, name)] in order -> a list YouTube accepts (LF-CHAPTERS), and notes on what changed.
    A chapter closer than 10 s to the next one is merged into it (the later name wins: that's where the
    talk actually is). The first chapter is always at 0. Fewer than 3 can't be fixed here: noted."""
    v = rule("LF-CHAPTERS")
    notes, out = [], []
    for t, name in sorted(((max(0.0, float(t)), n) for t, n in items), key=lambda x: x[0]):
        t = float(int(t))                        # YouTube reads whole seconds
        if out and t - out[-1][0] < v["min_len"]:
            notes.append(f"merged \"{out[-1][1]}\" into \"{name}\" (only {t - out[-1][0]:.0f} s apart)")
            t = out[-1][0]
            out.pop()
        out.append((t, name))
    if out and out[0][0] != 0:
        out[0] = (0.0, out[0][1])
    if len(out) < v["min_count"]:
        notes.append(f"only {len(out)} chapter(s): YouTube needs {v['min_count']}+ to show any "
                     "(add chapter beats to episode.json)")
    return out, notes


# ---------- long-form check ----------

def check_episode(meta: dict, title: str | None = None, cold_open_text: str | None = None) -> list[tuple[str, str, str]]:
    """[(level, rule_id, message)] for a finished episode. level: ok / warn."""
    out = []
    hook = float(meta.get("hook_length") or 0.0)
    talk_at = float(meta.get("offset") or hook)
    if hook:
        lo, hi = rule("LF-COLDOPEN-LEN")["ok"]
        mx = rule("LF-COLDOPEN-LEN")["max"]
        if hook > mx:
            out.append(("warn", "LF-COLDOPEN-LEN", f"cold open {hook:.0f} s: over {mx} s, trim bites"))
        elif not lo <= hook <= hi:
            out.append(("warn", "LF-COLDOPEN-LEN", f"cold open {hook:.0f} s (top shows run {lo}-{hi} s)"))
        else:
            out.append(("ok", "LF-COLDOPEN-LEN", f"cold open {hook:.0f} s"))
    lim = rule("LF-TALK-BY-2MIN")
    out.append(("warn" if talk_at > lim else "ok", "LF-TALK-BY-2MIN",
                f"conversation starts at {int(talk_at // 60)}:{int(talk_at % 60):02d}"
                + (" (top shows start by 2:00)" if talk_at > lim else "")))

    ch = meta.get("chapters") or []
    if len(ch) < rule("LF-CHAPTERS")["min_count"]:
        out.append(("warn", "LF-CHAPTERS", f"{len(ch)} chapter(s): YouTube shows none under 3"))
    else:
        out.append(("ok", "LF-CHAPTERS", f"{len(ch)} chapters"))
    d = rule("LF-CHAPTER-DENSITY")
    length = float(meta.get("length") or 0)
    times, titles = [], []
    for line in ch:
        t, _, name = str(line).partition(" ")
        try:
            secs = sum(int(x) * 60 ** i for i, x in enumerate(reversed(t.split(":"))))
        except ValueError:
            continue
        times.append(secs)
        titles.append(name.strip())
    if length >= d["from_min"] * 60 and times:
        spacing = length / 60 / len(times)
        out.append(("warn" if spacing > d["spacing_max_min"] else "ok", "LF-CHAPTER-DENSITY",
                    f"a chapter every {spacing:.1f} min" + (f" (top shows: every ~6-{d['spacing_max_min']} min; "
                                                            "add beats to episode.json)" if spacing > d["spacing_max_min"] else "")))
    wordy = [n for n in titles if len(n.split()) > d["title_words_max"]]
    if wordy:
        out.append(("warn", "LF-CHAPTER-DENSITY", f"chapter names over {d['title_words_max']} words: "
                    + "; ".join(wordy[:3]) + " (top shows use short plain topics, e.g. \"Scaling laws\")"))

    lens = [float(x) for x in meta.get("shot_lengths") or [] if x > 0]
    if len(lens) >= 8:
        cv = statistics.pstdev(lens) / max(1e-6, statistics.mean(lens))
        if cv < rule("LF-PACE-VARY")["min_cv"]:
            out.append(("warn", "LF-PACE-VARY", f"shot lengths too even (spread {cv:.2f}): reads like a timer"))
        else:
            out.append(("ok", "LF-PACE-VARY", f"{len(lens)} shots, average {statistics.mean(lens):.1f} s, "
                                              f"spread {cv:.2f}"))
    holds = meta.get("angle_holds") or []
    if holds and meta.get("two_cameras"):
        longest = max(holds)
        lim = rule("LF-MAX-HOLD")
        out.append(("warn" if longest > lim else "ok", "LF-MAX-HOLD",
                    f"longest time on one camera {longest:.0f} s" + (f" (aim under {lim:.0f} s)" if longest > lim else "")))

    if title and cold_open_text is not None:
        stop = {"a", "an", "the", "to", "of", "and", "or", "is", "i", "my", "we", "you", "it", "in", "on", "for",
                "what", "about", "our", "with", "that", "this", "can", "do", "did", "how", "why"}
        tw = {w.strip("?!.,:'\"").lower() for w in title.split()} - stop - {""}
        said = {w.strip("?!.,:'\"").lower() for w in cold_open_text.split()}
        hit = tw & said
        out.append(("ok" if hit or not tw else "warn", "LF-PROMISE",
                    f"cold open says the title's words: {', '.join(sorted(hit))}" if hit else
                    f"cold open never says the title's key words ({', '.join(sorted(tw))}): viewers can't tell "
                    "the promise will be met"))
    return out


def report(results: list[tuple[str, str, str]]) -> str:
    lines = ["Playbook check (what top podcast editors would flag):"]
    for lvl, rid, msg in results:
        lines.append(f"  {'ok' if lvl == 'ok' else ' !'} {msg}  [{rid}, {RULES[rid]['label']}]")
    return "\n".join(lines)


def _cold_open_text(clips: Path) -> str | None:
    for name in ("coldopen-made.json", "coldopen.json"):
        p = clips / name
        if p.exists():
            try:
                d = json.loads(p.read_text())
            except ValueError:
                continue
            parts = [b if isinstance(b, str) else str(b.get("text") or "") for b in d.get("lines") or []
                     if isinstance(b, (str, dict))]
            if any(parts):
                return " ".join(parts)
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.playbook", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips", nargs="?", type=Path, help="the episode's Clips folder (has episode-made.json)")
    ap.add_argument("--rules", action="store_true", help="list every rule with its label and source")
    a = ap.parse_args(argv)
    if a.rules or not a.clips:
        for rid, r in RULES.items():
            print(f"{rid} [{r['label']}] {r['rule']}\n    {r['source']}")
        return 0
    meta = json.loads((a.clips / "episode-made.json").read_text())
    res = check_episode(meta, meta.get("title"), _cold_open_text(a.clips))
    print(report(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
