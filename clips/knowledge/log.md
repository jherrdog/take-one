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
- Music bed under the long-form talk: top shows seem to use none in the body (C, not verified). Jeremy asked
  for audible music earlier (Dec 6). Measure real DOAC/Lex episodes before suggesting a change.
- Reaction cuts to the listener (DOAC, JRE): needs a second person on camera; design for Ep5 with Matt.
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
- Real shot lengths and music-bed levels need the video itself. Next try: Jeremy's Mac (it can reach YouTube)
  when it is connected to a study run, measuring with ffmpeg scene detection; or the built-in browser.
- Everything from Dec 18's open list.
