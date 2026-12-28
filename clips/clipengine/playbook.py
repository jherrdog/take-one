"""The editing playbook: what the study of top podcasts and of YouTube research found, as data + checks.

    python -m clipengine.playbook --rules              every rule, how sure we are, and its source
    python -m clipengine.playbook "<Clips folder>"     check a finished episode (reads episode-made.json),
                                                       or, before rendering, the cold-open plan (coldopen.json)

Each rule has an id (LF-* long form, SH-* shorts), a label A/B/C and a source:
  A = documented (the platform, the show's own team, peer-reviewed research)
  B = credible second-hand report
  C = our own inference: a guess until footage or analytics prove it
The long write-up with every source is in clips/knowledge/. Engine settings that come from a rule cite its id.

The checks never block a render and never change files: they print what a top editor would flag, so Claude
(or the team) can fix the plan. The one automatic fix is fix_chapters(): YouTube shows no chapters at all if the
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
    "LF-COLDOPEN-LEN": dict(label="A", value={"ok": (35, 120), "max": 150},
                            rule="Cold open 35-120 s, never over 2.5 min. Measured: Lex 36, ~81, ~128 s (3 of 6 episodes "
                                 "have one); Lenny's Podcast teasers 73, 91, 113 s; DOAC hooks ~60 s, trailers ~90 s (B, "
                                 "their team). Was 45-90 s, which flagged half the measured cold opens",
                            source="lexfridman.com transcripts (2026-12-19); Lenny's Podcast chapters on podcasts.apple.com "
                                   "(2026-12-26); https://www.journalism.co.uk/doacs-anthony-smith-on-creating-podcast-trailers/"),
    "LF-TALK-BY-2MIN": dict(label="A", value=180,
                            rule="The real conversation (the first topic) starts by about 2:30. Measured, 18 episodes "
                                 "of 5 shows: Modern Wisdom 0:00 (opens on the first question), Lex Fridman 0:33-3:33, "
                                 "Lenny's Podcast 1:13-2:30, DOAC 2:20-2:35, Huberman Lab 2:40-3:48; median 2:12. Warn "
                                 "past 3:00 (only the slowest 2 of 18 were later). The first 30 s is a named YouTube "
                                 "retention metric",
                            source="https://support.google.com/youtube/answer/9314415 ; "
                                   "https://lexfridman.com/andrew-callaghan-transcript/ ; DOAC chapters on podimo.com/"
                                   "castbox.fm (2026-12-24); Huberman Lab (2026-12-25) and Lenny's Podcast (2026-12-26) "
                                   "chapters on podcasts.apple.com; Modern Wisdom (2026-12-27) same"),
    "LF-CHAPTER-DENSITY": dict(label="A", value={"spacing_max_min": 12, "title_words_max": 11, "from_min": 20},
                               rule="Over 20 min, a chapter every ~4-12 min. Two measured title styles: Lex Fridman short "
                                    "topics (5 episodes, 20-24 chapters, one per 6.9 min, 1-6 words; Huberman Lab keyword lists, "
                                    "3 episodes, one per ~5 min, median 5 words) and DOAC full "
                                    "questions (3 episodes, one per 4.2-4.8 min, 36 titles 6-11 words, median 9). Warn "
                                    "over 11 words. YouTube calls chapters non-negotiable over 20 min",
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
    "LF-MAX-HOLD": dict(label="B", value=30.0,
                        rule="With two cameras, no single angle held over ~30 s. No show publishes this; auto-switching "
                             "tools default to 22 s (balanced) or 35 s (calm) before a reaction/other angle, with a "
                             "1.6-3 s shortest shot; 30 s sits between, fitting a calm, human show",
                        source="https://www.usepodswitch.com/how-it-works (vendor presets, read 2026-12-20); "
                               "https://blog.youtube/creator-and-artist-stories/the-definitive-guide-to-creating-engaging-podcast-content/"),
    "LF-SWITCH": dict(label="B", value={"min_shot": 2.0, "min_turn": 1.0, "cutaway": 3.0, "silence_wide": 1.5},
                      rule="Guest episodes: cut to whoever starts talking, on the change; a listener's short 'yeah' "
                           "(under 1 s) never cuts; no shot under 2 s; a 3 s cutaway to the listener or the wide "
                           "inside a long answer (see LF-MAX-HOLD); both talking or a long silence goes wide. "
                           "Tool defaults are documented (A: FireCut min shot 2 s, offset 0, cutaways 2-4 s; "
                           "Resolve SmartSwitch: active speaker by audio + lip movement, wide on silences); the 1 s "
                           "interjection and 1.5 s silence thresholds are ours (C), from users' complaints (B)",
                      source="https://learn.firecut.ai/features/multi-track/multi-track-video-editing ; "
                             "https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_New_Features_Guide.pdf ; "
                             "https://feedback.descript.com/feature-requests/p/automatic-multicam-force-minimum-scene-cut-length"),
    "LF-COLDOPEN-SHAPE": dict(label="B", value={"bites": (4, 9), "first_max": 10.0},
                              rule="Cold open built from 4-9 bites, the first one short (<= 10 s, open mid-thought on "
                                   "the surprising line), ending on an open question, never the answer (DOAC: hook -> "
                                   "lesson -> emotional turn -> cliffhanger; a mysterious teaser beat a value hook)",
                              source="https://callummcdonnell.substack.com/p/meet-the-viral-editor-behind-steven ; "
                                     "https://www.journalism.co.uk/doacs-anthony-smith-on-creating-podcast-trailers/"),
    "LF-ONE-ASK": dict(label="A", value=10,
                       rule="One short subscribe ask (<= 10 s) after the cold open, in the host's own words, never repeated "
                            "(DOAC 'the only favour I will ever ask')",
                       source="DOAC episode transcripts (podscripts.co)"),
    "LF-MUSIC-UNDER-TALK": dict(label="C", value=10.0,
                                rule="Music under the talk sits at least ~10 dB below the voice, with no drums or "
                                     "lyrics. Evidence: BBC research, ~60% of viewers struggle to follow speech, "
                                     "percussive music and lyrics over dialogue are 'especially troublesome', BBC "
                                     "suggests -4 dB on music (B, TV Technology 2013); listeners prefer the voice "
                                     "~5.5 dB above the level needed to understand it over music (Tang, Fazenda & Cox, "
                                     "Applied Sciences 2018, A; young normal-hearing listeners). The 10 dB floor is ours",
                                source="https://www.tvtechnology.com/miscellaneous/the-importance-of-speech-intelligibility ; "
                                       "https://www.mdpi.com/2076-3417/8/1/59/htm"),
    "LF-NO-SFX-BODY": dict(label="B", value=None,
                           rule="Booms/risers only in the cold open, never on emotional or faith moments, never in the body",
                           source="https://amemotoeditors.beehiiv.com/p/4-ways-the-diary-of-a-ceo-hooks-their-audience"),
    "LF-LOUDNESS": dict(label="B", value={"lufs": -14, "tp": -1},
                        rule="Even loudness, ads/clips match the body; YouTube turns loud audio down but never quiet up",
                        source="https://productionadvice.co.uk/stats-for-nerds/ ; "
                               "https://www.mixonline.com/the-wire/nugen-audio-talks-the-talk-for-popular-podcasts"),
    "LF-TV-SAFE": dict(label="A", value=0.05,
                       rule="All graphics, names, chapter cards and the badge inside the 5% graphics-safe margin "
                            "(96 x 54 px at 1080p; nothing at all past 3.5% action-safe) of EBU R 95 (A, the TV "
                            "standard). Why it matters on YouTube: podcasts are watched on TVs, 700M h/month (A), and "
                            "some TVs still crop the edges of the picture (C, our reading)",
                       source="https://tech.ebu.ch/docs/r/r095.pdf ; "
                              "https://blog.youtube/news-and-events/podcasts-living-room-in-2025/"),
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
    "SH-OPENER": dict(label="B", value={"window": 3.0},
                      rule="Open on the claim, result or number, not on a story set-up or throat-clearing ('Let me "
                           "tell you about the time...', 'I get this question all the time'). OpusClip (n=34,635 "
                           "clips, vendor, Jan-Mar 2026): story-setup openers rank lowest, outcome/showcase openers "
                           "~2x the lowest; Jefferson Fisher cuts this fluff; TikTok: state the proposition in 3 s (A)",
                      source="https://www.opus.pro/blog/anatomy-of-a-viral-tiktok-2026 ; "
                             "https://nathanbarry.com/how-jefferson-fisher-built-6m-followers-in-40-minutes-a-day-083/ ; "
                             "https://ads.tiktok.com/help/article/creative-best-practices"),
    "SH-LINE-BREAKS": dict(label="A", value={"cps": 20, "min_page": 5 / 6, "lines": 2, "chars": 42},
                           rule="Two-line caption pages break after punctuation or before a conjunction/preposition, "
                                "never after an article, possessive or pronoun; max 2 lines. Netflix's English guide "
                                "also sets 20 characters/second (adults), 5/6 s minimum and 7 s maximum per subtitle. "
                                "Word-synced short captions run faster than film subtitles; Szarkowska 2018 found "
                                "12-20 cps equally understood",
                           source="https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-USA-Timed-Text-Style-Guide ; "
                                  "https://partnerhelp.netflixstudios.com/hc/en-us/articles/215758617-Timed-Text-Style-Guide-General-Requirements"),
    "SH-RELATED-VIDEO": dict(label="A", value=None,
                             rule="Link each Short to the full episode with YouTube's Related video (a tap-through "
                                  "link under the channel handle in the Shorts player; own channel, public or "
                                  "unlisted, needs advanced features). Set in YouTube Studio after upload; YouTube "
                                  "documents no API, so the posting step names it as the one step by hand",
                             source="https://support.google.com/youtube/answer/14075157"),
    "SH-OVER-60": dict(label="A", value=60,
                       rule="Shorts may run 3 min (YouTube since Oct 2024; Reels 3 min; Bluesky 3 min, later 10). But "
                            "a Short over 1 min with ANY active copyright claim is blocked worldwide and not monetized "
                            "until the claim is resolved; 1 min or less: no change. Over 60 s the quality report says "
                            "so (pass, a note): our music is generated, so a claim would be a false match",
                       source="https://support.google.com/youtube/answer/15424877 ; "
                              "https://techcrunch.com/2025/03/10/bluesky-now-lets-users-upload-videos-that-are-up-to-3-minutes-long/embed/"),
    "SH-CAPTION-SIZE": dict(label="A", value=(0.039, 0.045),
                            rule="Caption line height 3.9-4.5% of the frame height on 9:16 video (BBC subtitle "
                                 "guidelines; 7-8% on 16:9). Ours: 90 px of 1920 = 4.7%, a touch above the range on "
                                 "purpose: 2-4 words a page, not full subtitle lines (C). Warn below the floor.",
                            source="https://bbc.github.io/subtitle-guidelines/ (read via its published copies)"),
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


# ---------- music under the talk (LF-MUSIC-UNDER-TALK) ----------

def speech_to_music_db(voice, music, voice_env, talk_end: int | None = None) -> float | None:
    """How far the voice sits above the music during the talk, in dB (RMS over the talking samples only).
    voice, music: mono sample arrays of the same span; voice_env: the voice's smoothed level."""
    import numpy as np
    n = min(len(voice), len(music), len(voice_env), talk_end or len(voice))
    if n <= 0:
        return None
    env = np.asarray(voice_env[:n])
    talking = env > 0.3 * float(np.percentile(env, 95))
    if talking.sum() < 1000:
        return None
    v = float(np.sqrt(np.mean(np.asarray(voice[:n])[talking] ** 2)))
    m = float(np.sqrt(np.mean(np.asarray(music[:n])[talking] ** 2)))
    if m <= 1e-9:
        return None                       # no music under the talk at all
    return round(20 * np.log10(max(v, 1e-9) / m), 1)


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
                + (" (top shows: median 2:12, nearly all by 3:00)" if talk_at > lim else "")))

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
                    f"a chapter every {spacing:.1f} min" + (f" (top shows: every ~4-{d['spacing_max_min']} min; "
                                                            "add beats to episode.json)" if spacing > d["spacing_max_min"] else "")))
    wordy = [n for n in titles if len(n.split()) > d["title_words_max"]]
    if wordy:
        out.append(("warn", "LF-CHAPTER-DENSITY", f"chapter names over {d['title_words_max']} words: "
                    + "; ".join(wordy[:3]) + " (top shows use a short topic or one plain question)"))

    lens = [float(x) for x in meta.get("shot_lengths") or [] if x > 0]
    if len(lens) >= 8:
        cv = statistics.pstdev(lens) / max(1e-6, statistics.mean(lens))
        if cv < rule("LF-PACE-VARY")["min_cv"]:
            out.append(("warn", "LF-PACE-VARY", f"shot lengths too even (spread {cv:.2f}): reads like a timer"))
        else:
            out.append(("ok", "LF-PACE-VARY", f"{len(lens)} shots, average {statistics.mean(lens):.1f} s, "
                                              f"spread {cv:.2f}"))
    stm = meta.get("speech_to_music_db")
    if stm is not None:
        lim = rule("LF-MUSIC-UNDER-TALK")
        out.append(("warn" if stm < lim else "ok", "LF-MUSIC-UNDER-TALK",
                    f"voice sits {stm:.0f} dB above the music during the talk"
                    + (f" (keep it {lim:.0f} dB+ so every word is clear, also on TVs)" if stm < lim else "")))
    holds = meta.get("angle_holds") or []
    if holds and meta.get("two_cameras"):
        longest = max(holds)
        lim = rule("LF-MAX-HOLD")
        out.append(("warn" if longest > lim else "ok", "LF-MAX-HOLD",
                    f"longest time on one camera {longest:.0f} s" + (f" (aim under {lim:.0f} s)" if longest > lim else "")))

    boxes, frame = meta.get("graphics_boxes"), meta.get("frame") or (1920, 1080)
    if boxes:
        out += check_safe_area(boxes, *frame)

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


def check_safe_area(boxes: list[dict], w: int, h: int) -> list[tuple[str, str, str]]:
    """LF-TV-SAFE on measured graphics: [{"style", "text", "box": [x0, y0, x1, y1]}] (episode.graphics_boxes)."""
    m = rule("LF-TV-SAFE")
    mx, my = round(w * m), round(h * m)
    bad = []
    for b in boxes:
        x0, y0, x1, y1 = b["box"]
        miss = max(mx - x0, my - y0, x1 - (w - mx), y1 - (h - my))
        if miss > 0:
            bad.append(f"{b['style']} \"{b['text']}\" {miss} px past it")
    if bad:
        return [("warn", "LF-TV-SAFE", f"{len(bad)} graphic(s) outside the TV-safe margin ({mx} x {my} px): "
                 + "; ".join(bad[:3]))]
    return [("ok", "LF-TV-SAFE", f"all {len(boxes)} graphics inside the TV-safe margin")]


# ---------- shorts opener (SH-OPENER) ----------

SETUP_OPENERS = (   # story set-ups and throat-clearing: the line before the point
    "let me tell you", "so the other day", "the other day", "i want to talk about", "today i want",
    "in today's", "i get asked", "i get this question", "people ask me", "a lot of people ask",
    "i was thinking", "so basically", "so yeah", "you know what", "one time", "a few years ago",
    "a couple years ago", "back when", "i remember when", "so i was", "before we start", "real quick",
)


def opener_note(first_words: list[str]) -> tuple[str, str] | None:
    """(level, message) about how a short opens, from its first words (about 3 s), or None if unremarkable."""
    text = " ".join(first_words).lower()
    bare = " ".join(w.strip(".,!?\"'") for w in text.split())
    for p in SETUP_OPENERS:
        if bare.startswith(p) or bare.startswith("so " + p) or bare.startswith("and " + p):
            return ("warn", f"opens on a set-up (\"{' '.join(first_words[:6])}...\"): start on the point itself, "
                            "the claim, result or number [SH-OPENER]")
    if any(ch.isdigit() for ch in text) or "$" in text:
        return ("ok", "opens on a number or result (the strongest kind of opener in the clip data) [SH-OPENER]")
    return None


# ---------- cold-open plan check (before rendering) ----------

def check_coldopen(plan: dict, transcript: dict) -> list[tuple[str, str, str]]:
    """[(level, rule_id, message)] for Clips/coldopen.json, from the transcript alone (seconds, no render).
    Length is an estimate: the bites as cut, plus a small gap between them; the score's tail and the title
    card come on top."""
    from .coldopen import resolve_bites
    out = []
    spec = plan.get("bites") or []
    if not spec:
        return [("warn", "LF-COLDOPEN-SHAPE", "no bites in coldopen.json")]
    try:
        bites = resolve_bites(spec, transcript)
    except (KeyError, IndexError) as e:
        return [("warn", "LF-COLDOPEN-SHAPE", f"a bite points at a sentence that isn't in the transcript ({e})")]
    lens = [b["end"] - b["start"] for b in bites]
    est = sum(lens) + 0.25 * max(0, len(bites) - 1) + sum(b.get("black", 0.0) for b in spec)
    lo, hi = rule("LF-COLDOPEN-LEN")["ok"]
    mx = rule("LF-COLDOPEN-LEN")["max"]
    lvl = "warn" if est > mx or est < lo - 10 or est > hi + 10 else "ok"
    out.append((lvl, "LF-COLDOPEN-LEN", f"cold open about {est:.0f} s before music tail and title"
                + ("" if lvl == "ok" else f" (top shows {lo}-{hi} s)")))
    n_lo, n_hi = rule("LF-COLDOPEN-SHAPE")["bites"]
    n = len(spec)
    out.append(("ok" if n_lo <= n <= n_hi else "warn", "LF-COLDOPEN-SHAPE",
                f"{n} bites" + ("" if n_lo <= n <= n_hi else f" (aim for {n_lo}-{n_hi}: hook, the person, the turn, "
                                                          "the question)")))
    first_len = sum(l for b, l in zip(bites, lens) if b.get("s") == spec[0].get("s"))
    fm = rule("LF-COLDOPEN-SHAPE")["first_max"]
    if first_len > fm:
        out.append(("warn", "LF-COLDOPEN-SHAPE", f"first bite runs {first_len:.0f} s: open on the one surprising "
                                                 f"line (under {fm:.0f} s), use \"from\"/\"to\" to trim it"))
    last = bites[-1]["text"].strip()
    if last.endswith(".") and not any(b.get("section") == "D" for b in spec[-2:]):
        out.append(("warn", "LF-COLDOPEN-SHAPE", f"ends on a finished statement (\"...{last[-40:]}\"): end on the "
                                                 "open question or cut the answer off before it lands"))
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
    if not (a.clips / "episode-made.json").exists() and (a.clips / "coldopen.json").exists():
        res = check_coldopen(json.loads((a.clips / "coldopen.json").read_text()),
                             json.loads((a.clips / "transcript.json").read_text()))
        print(report(res))
        return 0
    meta = json.loads((a.clips / "episode-made.json").read_text())
    res = check_episode(meta, meta.get("title"), _cold_open_text(a.clips))
    print(report(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
