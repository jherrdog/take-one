# Study log

One entry per day. Long-form study at 10 AM ET, shorts at 11 AM ET, Dec 18-28, 2026.

## Day 1 - 2026-12-18 (started 3:20 PM ET, both studies)
Studied: DOAC (most documented), Lex Fridman, JRE, Hot Ones, Flagrant, Lenny's, Modern Wisdom, Dwarkesh,
Theo Von; YouTube's own help/blog pages; MrBeast memo; film cut research. Shorts: YouTube/TikTok/Instagram
official statements, Emplifi Reels study, subtitle reading-speed study, Jefferson Fisher, Riley Brown,
Hormozi captions, clip-channel advice. Details + sources: longform.md, shorts.md.

Already true in the engine before today (the study confirms it): transcript-first cold open (DOAC's method),
cold open lands on the title, no booms outside the cold open, -14 LUFS / -1 dBTP, speech + face + claim in the
first seconds of a short, 2-4 word captions with one keyword colour, no music under shorts, own badge only.

Changed in the code:
- New clipengine/playbook.py: every rule as data with label + source; "Playbook check" after every episode.
- Chapters always follow YouTube's rules (0:00 first, 10 s+ apart; fewer than 3 is flagged). Before, a
  plan with beats close together produced a list YouTube silently ignores.
- Long-form shot lengths vary (6.5-10.5 s aim) instead of a fixed ~8.5 s timer (LF-PACE-VARY, C).
- Bug found while testing: when one 5 s stretch of talk had no pause, the rest of that piece stayed on one
  framing (338 s in a synthetic test). Now it cuts at the next pause.
- Shorts sweet spot 20-50 s (was 45 s upper): Fisher's 45-50 s and OpusClip's 41 s median (B).
- Shorts plan check flags a batch that shares one template (YouTube inauthentic-content policy, A).

Open questions for the next days (not acted on, evidence too weak):
- Caption height: a vendor (Cut.Pro) cites Meta's ad safe zone (bottom 35%); our captions sit at ~70% of the
  height. Find Meta's and YouTube's official organic safe zones before moving anything.
- Music bed under the long-form talk: top shows seem to use none in the body (C, not verified). the first studio asked
  for audible music earlier (Dec 6). Measure real DOAC/Lex episodes before suggesting a change.
- Reaction cuts to the listener (DOAC, JRE): needs a second person on camera; design for the first guest episode.
- Real measured shot lengths from top episodes (none published): measure from public videos ourselves.

## Day 2 - 2026-12-19, 10 AM ET (long form)
Tried to measure real cut rates and music levels from top episodes: YouTube (and lexfridman.com,
podscripts.co) are blocked from the cloud machine's own network, so no video or audio could be measured.
Measured what is published instead: chapter lists and timings of 6 Lex Fridman episodes, plus DOAC's own team
describing its process (6-8 h recorded -> 2-2.5 h; 5-7k test viewers with eye tracking pick the trailer).

Changed in the code:
- New rule LF-CHAPTER-DENSITY (A, measured): episodes over 20 min get a warning if chapters are sparser than
  one per ~12 min, or if a chapter name runs over 6 words.
- LF-TALK-BY-2MIN now cites the measured range (0:33-3:33, median ~1:40).

Still open:
- Real shot lengths and music-bed levels need the video itself. Next try: the host's Mac (it can reach YouTube)
  when it is connected to a study run, measuring with ffmpeg scene detection; or the built-in browser.
- Everything from Dec 18's open list.
## Day 2 - 2026-12-19, 11 AM ET (shorts)
Question: where do the apps' own buttons and text cover a short? (open since day 1). Found: no app publishes
an organic safe zone; TikTok and Meta publish ad zones; YouTube's are third-party measurements. Details in
shorts.md.

Changed in the code:
- New rule SH-SAFE-ZONES (B). Caption pages max 756 px wide (was 880), so centred lines stay clear of the
  like/comment/share column; wider pages go on two lines. The quality gate warns on any line under it and its
  fix is the existing "shorter caption lines".
- Note: the one-thought shorts rewrite (Dec 18, product thread) replaced the day-1 length/batch checks in
  quality.py and plancheck.py with its own rules; the playbook keeps SH-SWEET-LEN and SH-VARIETY as knowledge.

Still open:
- Verify caption height and badge position on real phone screenshots of a posted short (YouTube, TikTok,
  Instagram). Needs the host's phone or a posted test short; nothing moved without that.
- Measured caption sizes and cut rates of top podcast-clip channels (needs video; YouTube blocked in cloud).

## Day 3 - 2026-12-20, 10 AM ET (long form)
Researched speaker/reaction switching (no show publishes rules; tool presets are the best numbers, B).
Changed in the code:
- New rule LF-COLDOPEN-SHAPE + playbook.check_coldopen(): checks coldopen.json from the transcript BEFORE the
  render (seconds): estimated length vs 45-90 s, 4-9 bites, a short first bite (<= 10 s), ending on an open
  question rather than a finished statement. Runs automatically in clipengine.run before the cold-open step,
  and by hand with `python -m clipengine.playbook "<Clips folder>"` when no episode is made yet.
- LF-MAX-HOLD re-labelled B with the tool presets as evidence (value stays 30 s).
Still open:
- Long-form two-person switching (follow the talker, reactions) for guest episodes: design before Ep5.
- Measuring real shot lengths and music levels (needs the host's Mac; YouTube blocked in the cloud).

## Day 3 - 2026-12-20, 11 AM ET (shorts)
Researched openers: what the first sentence of a short should be. Evidence is vendor data (B) + platform
guidance (A); details in shorts.md.
Changed in the code:
- New rule SH-OPENER + playbook.opener_note(); plancheck flags story set-ups and throat-clearing in the first
  3 s ("let me tell you", "I get this question", "the other day"...) and notes number/result openers.
Still open:
- Caption height and badge position on real phone screenshots of a posted short.
- Measured caption sizes and cut rates of top podcast-clip channels (needs video).

## Day 4 - 2026-12-21, 10 AM ET (long form)
Question: music under the talk (open since day 1). Evidence: BBC research (B) + a 2018 listening study (A);
no show publishes its own bed level. Details in longform.md.
Changed in the code:
- episode.py measures the voice-to-music ratio while the host talks (episode-made.json "speech_to_music_db").
- New rule LF-MUSIC-UNDER-TALK (C, threshold 10 dB) in the Playbook check.
Still open: measure real episodes' audio and shot lengths (the host's Mac can reach YouTube); two-person
switching for guest episodes.

## Day 4 - 2026-12-21, 11 AM ET (shorts)
Researched caption reading speed and line breaks (Netflix timed-text guide, A; reading-speed study, B).
Changed in the code: caption pages/headlines split on two lines at natural phrase breaks (rule SH-LINE-BREAKS,
shorts._break_cost). Page speed unchanged (reason in shorts.md).
Still open: caption height + badge on real phone screenshots; measured caption sizes/cut rates of top channels.

## Day 5 - 2026-12-22, 10 AM ET (long form)
Question: where on-screen graphics may sit so TVs never crop them (podcasts on TVs: 700M h/month, A).
Answer: EBU R 95 graphics-safe area, 5% from every edge (A). Details in longform.md 6b.
Changed in the code:
- Episode graphics (name, chapter cards, Pitch an App cards, link line, corner badge) moved inside the
  5% margin; long card lines shrink to fit instead of running off the right edge.
- episode.graphics_boxes() draws every graphic alone with libass and measures where it really lands;
  rule LF-TV-SAFE (now A) checks it in the Playbook check (episode-made.json "graphics_boxes").
- Before: 13 of 14 graphics outside the margin. After: all inside (test plan + synthetic render).
Still open: real-episode measurements (needs the host's Mac); two-person switching for guest episodes.

## Day 5 - 2026-12-22, 11 AM ET (shorts)
Researched caption size: BBC subtitle guidelines (A) say 3.9-4.5% of frame height on vertical video.
Ours is 4.7% (90 px of 1920): kept, a touch bigger on purpose for 2-4 word pages. Details in shorts.md.
Changed in the code: rule SH-CAPTION-SIZE; quality.py reads the caption sizes the file really uses
(was a fixed 90) and warns when captions fall under 75 px. Report labels in episode.graphics_boxes cut at a
word (product thread's note).
Still open: caption height + badge on real phone screenshots; measured caption sizes/cut rates of top channels.

## Day 6 - 2026-12-23, 10 AM ET (long form)
Question (open since day 1): guest episodes, two people on two cameras. The engine had nothing for this
(its second camera is a side angle of the host). Researched documented auto-switch settings (Resolve
SmartSwitch, FireCut defaults, A) and users' complaints (Descript, B). Details in longform.md.
Changed in the code: new clipengine/switcher.py (speaker turns from one mic per person, camera plan) and
rule LF-SWITCH; tests/switcher_selftest.py in CI. Removed a guest's name from the knowledge notes.
Not tested on real footage. Still open: wire the switcher into the episode render once a two-mic,
two-camera recording exists; real-episode measurements.

## Day 6 - 2026-12-23, 11 AM ET (shorts)
Question: is our pause-cut pace ever too fast? Two 2024 studies (A): comprehension holds to 2x speed;
slower teachers liked slightly more. Verdict: no code change, evidence too weak for a rule (shorts.md).
Left to PR 37 (another thread): the five questions for every short, incl. music.
Still open: caption height + badge on real phone screenshots; measured caption sizes/cut rates of top
channels (both need Jeremy's Mac or phone).

## Day 7 - 2026-12-24, 10 AM ET (long form)
Measured 3 recent DOAC episodes' published chapters (A): talk starts 2:20-2:35; a chapter every ~4.5 min;
titles are 6-11 word questions (median 9). Corrected our rules, which were built on Lex alone:
LF-TALK-BY-2MIN now warns past 2:40 (was 2:00, which would have flagged DOAC itself) and
LF-CHAPTER-DENSITY allows chapter names up to 11 words (was 6). Runbook line updated.
Not built (on purpose): wiring the guest switcher into the render waits for a real two-person recording
(we don't know its file layout yet; building blind would be guessing).
Still open: real-episode audio/shot measurements (needs Jeremy's Mac).

## Day 7 - 2026-12-24, 11 AM ET (shorts)
Checked platform length limits (A: YouTube help). Shorts can run 3 min, but over 1 min any copyright claim
blocks the Short worldwide. Our 6-90 s one-thought range stays; the quality report now notes the claim risk
on shorts over 60 s (rule SH-OVER-60, a note, not a fail). Details in shorts.md.
Still open: caption height + badge on real phone screenshots; measured caption sizes/cut rates of top
channels (both need Jeremy's Mac or phone).

## Day 8 - 2026-12-25, 10 AM ET (long form)
Measured 3 Huberman Lab episodes' published chapters (A): talk starts 2:40-3:48, a chapter every ~5 min,
keyword-list titles (median 5 words). With Lex and DOAC: 12 episodes, 3 shows, talk starts median 2:23.
Changed: LF-TALK-BY-2MIN warns past 3:00 (the data, not a guess); chapter rule cites all 3 shows (no
threshold change needed). Runbook line updated.
Still open: real-episode audio/shot measurements (needs Jeremy's Mac); guest switcher wiring (needs a real
two-person recording).

## Day 8 - 2026-12-25, 11 AM ET (shorts)
Re-checked every posting platform's caps. X 140 s (A) fits our 90 s max. Bluesky now 10 min / 300 MB (B).
Changed: publish.py Bluesky cap updated; file-size caps checked in the kit (an upload that would fail is
flagged before posting, not at post time). Test added to publish_selftest.
Still open: caption height + badge on real phone screenshots; measured caption sizes/cut rates of top
channels (both need Jeremy's Mac or phone).

## Day 9 - 2026-12-26, 10 AM ET (long form)
Measured 3 Lenny's Podcast episodes (A): teaser/cold open 73-113 s, first topic 1:13-2:30, a chapter every
3-5.6 min, a recurring named closer ("Lightning round"). Changed: LF-COLDOPEN-LEN ok range 35-120 s
(was 45-90: it flagged half of the measured top-show cold opens), hard warn over 150 s. Talk-start rule
now cites 15 episodes of 4 shows (median 2:20); its 3:00 warning holds. Merged latest main.
Still open: real-episode audio/shot measurements (needs Jeremy's Mac); guest switcher wiring.

## Day 9 - 2026-12-26, 11 AM ET (shorts)
Researched how a short leads to the full episode: YouTube's Related video link (A, help page), set only in
YouTube Studio (no documented API). Changed: post.py names it as the one step by hand after posting Shorts
(rule SH-RELATED-VIDEO); test in publish_selftest. Possible faster route: set it with the built-in browser.

## Day 10 - 2026-12-27, 10 AM ET (long form)
Measured 3 Modern Wisdom episodes (A): opens straight on the first question, a chapter every ~5-8 min,
question titles, a fixed named last chapter. With 5 shows (18 episodes) our rules hold: talk-start median
2:12, warn past 3:00 unchanged; cold-open and chapter rules unchanged. Seen in 3 of 5 shows: a fixed,
named closing segment (left to the host to decide, not built).
Full synthetic episode render: every Playbook check ran (talk start, chapters, pace, music under talk,
TV-safe graphics). Fixed one report line to neutral wording ("during the talk").

## Day 10 - 2026-12-27, 11 AM ET (shorts)
Researched TikTok's Creator Rewards Program (A): pays only for original videos over 1 minute, on watch
time, finish rate, search value and engagement. No code change: our one-thought range (6-90 s) already
allows it, and stretching thoughts to 60 s would break the host's "don't force the time" rule.

## Day 11 - 2026-12-28, 10 AM ET (long form, last day)
Wrap-up: merged latest main, all 20 selftests pass. Wrote "What the 10 days built" in README.md (25 rules:
15 A, 8 B, 2 C; what is measured; what is still a guess). No new rule today.

## Day 11 - 2026-12-28, 11 AM ET (shorts, last day)
Wrap-up. No new rule: the summary in README.md covers the shorts side. Open for later (needs the host's
phone or Mac): caption height and badge on real phone screenshots; measured caption sizes and cut rates of
top podcast-clip channels. The study's scheduled runs are switched off after today.
