# Long-form episodes: what the great ones do, and what is proven

Labels: **A** documented, **B** credible second-hand, **C** our inference (see README). Day it was added in brackets.

## What we could not find (be honest about the gaps) [Dec 18]
- No published average shot length for ANY podcast. Every "cut every N seconds" number for the body of an
  episode is our inference (C).
- No editor interviews for Lex Fridman, Huberman, Modern Wisdom, Call Her Daddy, Flagrant, My First Million,
  Smartless, Jay Shetty, Mel Robbins or Colin & Samir's own show. Later study days look again.
- Sites that compare many podcasts at once (vidpros.com, playpodcasts.com) contradict each other
  (e.g. Rogan 3 vs 4 cameras). Used only as weak B.

## The shows [Dec 18]

**Diary of a CEO (Flight Story)** - the most documented, and the first studio's favourite.
- Trailers (cold opens) about 90 s with a full story arc; music drops in and dips out; reaction shots;
  cinema-trailer feel. (A) https://www.journalism.co.uk/doacs-anthony-smith-on-creating-podcast-trailers/
- A "mysterious teaser" hook beat a value-driven hook: +15% CTR, 3x viewers. (A, same source)
- The trailer editor cuts the ~2 h episode to ~1 h of best bites, transcribes them, and builds the story
  in a text document BEFORE touching video. (B) https://callummcdonnell.substack.com/p/meet-the-viral-editor-behind-steven
  -> our engine already does this (Claude writes coldopen.json from the transcript).
- Structure: hook -> life lesson -> emotional rollercoaster -> cliffhanger; several re-hooks; opening on the
  guest in the chair beat opening on b-roll in their tests. (B, same source)
- Hook editing: ~60 s; open on the most controversial line; cut answers before they finish; quick cuts
  in the hook (~2.5-3 s) unless an emotional moment needs to breathe; booms/text/reaction cuts hide cuts;
  fade to black after. (B) https://amemotoeditors.beehiiv.com/p/4-ways-the-diary-of-a-ceo-hooks-their-audience
- Episode: teaser (~0-2 min) -> ONE subscribe ask ("the only favour I will ever ask") -> conversation by
  02:00; sponsor reads mid-episode; chapters through the whole episode. (A, episode transcripts)
- Replaced 6 mixed cameras because colours didn't match; goal "a more consistent look across all episodes".
  (A) https://www.panoramaaudiovisual.com/?p=202000

**Lex Fridman** - cold open 0:00-0:36 (a guest quote), short intro, conversation at 1:18, ~20 chapters per
3 h episode. (A) https://lexfridman.com/andrew-callaghan-transcript/ . Black curtain, locked-off cameras,
few cuts, no graphics (B, weak).

**Joe Rogan Experience** - 4 fixed cameras, producer switches live to whoever speaks, a wide overview, web
pages/videos full screen or picture-in-picture. (B) https://jrelibrary.com/articles/joe-rogan-experience-podcast-equipment-studio-setup/

**Hot Ones** - 4 cameras on the guest; 2-3 days to cut one interview; ~10 days shoot to publish.
(A) https://thewrap.com/how-hot-ones-gets-made-sean-evans-interview

**Flagrant** - a mixer meters loudness at the end so "every clip and ad read sits at the same volume".
(A) https://www.mixonline.com/the-wire/nugen-audio-talks-the-talk-for-popular-podcasts

**Lenny's Podcast** - one camera + 3-point light; producer cuts filler and slow sections, adds music and the
separately recorded intro; "get to the valuable content quickly", recap after tangents; ~62% of views from
YouTube discovery. (A) https://www.lennysnewsletter.com/p/my-podcast-tech-stack-workflows-and

**Modern Wisdom** - Chris Williamson did every edit, title, thumbnail and clip himself until ~episode 700.
(A) https://rosetta.to/u/chriswillx/reflecting-on-1000-episodes . No style documentation found.

**Theo Von** - full episodes on main channel, 10-30 min clips on a second channel, plus Shorts. (B)

## Measured from public episode pages [Dec 19]
YouTube itself is blocked from our cloud machine, so day 2 measured what the shows publish: Lex Fridman's
official transcript pages (chapter lists with timestamps). Sample: 6 episodes (Jensen Huang, Demis Hassabis 2,
Sundar Pichai, Marc Andreessen 2, DeepSeek/Dylan Patel + Nathan Lambert, Andrew Callaghan). Small sample, one show.
- Conversation starts at 0:33, 1:09, 1:18, 2:06, 2:18, ~3:33: median ~1:40. (A, measured)
- Cold-open highlight clip: 3 of 6 have one (Demis ~1:21 long incl. setup, Sundar ~2:08, Callaghan 0:36);
  the others open straight on Lex's intro. So a cold open is common, not universal. (A, measured)
- Chapters: 20-24 per episode whatever the length (2 h to 4 h 54 m), i.e. one every 5.8, 6.1, 6.9, 9.1, 12.3 min;
  median ~6.9 min. Titles are short plain topics, 1-6 words ("Scaling laws", "Video games", "Mortality").
- Sponsor reads: Lex's pages show none in the conversation; his intro says "check out our sponsors in the
  description". One page puts a read near 1:24 (Jensen); unclear. (A, measured, partly unclear)

**DOAC measured from published chapter lists** (day 7, 2026-12-24; A, measured, 3 episodes from early 2026:
Ray Dalio, a vitamin D expert, an aging expert; read on podimo.com and castbox.fm, YouTube is blocked here):
- First topic chapter after "Intro": 2:35, 2:20, 2:26. So DOAC talk starts ~2:20-2:35, not by 2:00 as our
  day-1 note said (corrected; LF-TALK-BY-2MIN now warns past 2:40).
- Chapters: 17, 26 (incl. 2 "Ads"), 14; median gap 4.8, 4.2, 4.7 min; longest 10.5, 15.7, 7.8 min.
- Titles are full plain questions or claims, 6-11 words, median 9 (36 titles), e.g. "Why Vitamin D Isn't
  Actually A Vitamin", "Are Sleep Chronotypes Actually Real Or Just A Myth?". Lex uses 1-6 word topics.
  Both work at the top, so LF-CHAPTER-DENSITY now allows up to 11 words (was 6).
- For us (C): either style fits; question titles suit a faith-and-AI show that asks real questions.

**Huberman Lab measured from published chapter lists** (day 8, 2026-12-25; A, measured, 3 recent guest
episodes, 2h15-2h37, read on podcasts.apple.com):
- First topic after the host's intro: 2:40, 3:48, 2:43.
- 26-30 chapters each, sponsor reads as their own chapters (3-4 per episode); one per 4.9-5.8 min; longest
  gap 8.5-11.8 min.
- Titles are keyword lists ("Attention, Personal Relevance, Salience Network"), median 5 words (sample 15).
- Across 3 shows (12 episodes) the talk starts 0:33-3:48, median 2:23. LF-TALK-BY-2MIN now warns past 3:00
  (was 2:40 yesterday, 2:00 before): only the slowest 2 of 12 started later. The id keeps its old name.

**Lenny's Podcast measured from published chapter lists** (day 9, 2026-12-26; A, measured, 3 recent episodes,
73-77 min, on podcasts.apple.com; a top tech interview show, the closest in topic to ours):
- Every episode opens with a "Teaser" (cold open): 73, 113, 91 s (the last then a 59 s "Introduction").
- First topic at 1:13, 1:53, 2:30.
- 13, 25, 14 chapters: one per 5.6, 3.0, 5.5 min. Titles are plain sentences or questions, ~4-10 words.
- Each episode ends on the same named segment, "Lightning round" (a recurring closer, like our Pitch an App).
- Changed: LF-COLDOPEN-LEN ok range 35-120 s (was 45-90, which flagged half of what top shows measure:
  Lex 36/~81/~128, Lenny 73/91/113); warn hard over 150 s. LF-TALK-BY-2MIN source now 15 episodes, 4 shows,
  median 2:20; the 3:00 warning holds.

**Modern Wisdom measured from published chapter lists** (day 10, 2026-12-27; A, measured, 3 recent guest
episodes, 1h22-1h49, on podcasts.apple.com):
- No intro chapter: the first chapter at 0:00 is already a question ("Have We Exhausted Stoicism?").
- 13, 17, 17 chapters: one per 8.4, 5.8, 4.8 min. Titles are questions, ~5-9 words (DOAC style).
- Every episode ends on the same named chapter, "Where to Find <guest>".
- A fixed, named last segment is now seen in 3 of 5 shows (Lenny "Lightning round", Modern Wisdom "Where to
  Find", Huberman "Zero-Cost Support"; A, measured). Not built: our closer is a choice for the host (C).
- Rules hold with 5 shows: talk starts median 2:12 over 18 episodes; 3:00 warning unchanged.

**DOAC from its own team** (Georgie Holt, Flight Story, "How I Work" podcast, 2025-08-20; A, first-party):
- Conversations are recorded for 6-8 hours, then edited down to 2-2.5 hours.
- "Pre Watch": 5,000-7,000 test viewers watch each episode with eye tracking and mark interesting parts;
  the "interest curve" decides what goes in the trailer (cold open) and the packaging, so editing is not
  driven by staff taste. https://www.iheart.com/podcast/239-how-i-work-31072293/episode/bonus-behind-the-scenes-of-diary-of-a-ceo-how-the-team-built-48-ai-tools-and-saved-62000-hours-290218708
  -> For us (C): the closest thing we have is the host's own reactions and, later, YouTube's retention graph
  for his episodes. The cold open should be built from the moments a real viewer reacts to, not the ones that
  sound clever on paper.
- An outside company, Longwave, edits "about 95%" of the main video; DOAC's team does intros and final
  touches; iZotope RX for sound. (B, the editor's own marketing page)
  https://www.wearelongwave.com/case-studies-post/case-study-the-diary-diary-of-a-ceo

## Switching between people and angles [Dec 20]
- No top show publishes its switching rules. The best numbers are auto-switch tools' presets (B, vendor):
  podswitch "Balanced" = shortest shot 1.6 s, longest before a reaction/other angle 22 s; "Calm" 3 s / 35 s;
  "Energetic" 1 s / 12 s. A switch lands a fraction of a second BEFORE the new speaker starts; after a pause the
  shot goes to a listener (usually the last speaker); a reaction shot is placed where that listener isn't
  talking; the wide shot is used when nobody leads. https://www.usepodswitch.com/how-it-works
- "Two seconds is a common floor" for a shot (B, weak, a competitor's blog).
  https://editbuddy.app/blog/autopod-multicam-alternative-premiere-pro
- For this show (C): a calm, human show sits between Calm and Balanced: our LF-MAX-HOLD 30 s stays.
- Day 6 [Dec 23], documented tool settings (A, vendor docs):
  - DaVinci Resolve 20 Multicam SmartSwitch: finds the active speaker from audio plus video cues such as lip
    movement; settings Minimum Edit Duration, Edit Change Delay, Wide Angle Frequency (low/medium/high),
    optional wide shot for intro/outro and silences; meant as a first pass. No defaults published.
    https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_New_Features_Guide.pdf
  - FireCut defaults: minimum shot 2 s (range 0.5-5), cut offset 0 s, wide shots 0%, cutaways on: max shot 60 s,
    cutaway 2-4 s; optional mute of off-screen speakers. https://learn.firecut.ai/features/multi-track/multi-track-video-editing
  - Descript users (B): automatic multicam makes "split-second scenes" when someone says "yes" or "mm-hmm";
    350+ scenes in an hour. https://feedback.descript.com/feature-requests/p/automatic-multicam-force-minimum-scene-cut-length
  - Built: clipengine/switcher.py (rule LF-SWITCH): cut on the change, ignore interjections under 1 s (C),
    2 s minimum shot, 3 s cutaway inside answers over 30 s, wide for crosstalk and silences over 1.5 s (C).
    Speaker turns from one mic per person (each mic louder by 6 dB for its own person).
    NOT TESTED on real footage: needs a two-mic, two-camera recording. Not yet wired into the episode
    render; try it on real files with `python -m clipengine.switcher host.wav guest.wav [--wide]`.

## Music under the talk [Dec 21]
- No top show publishes whether it plays a bed under the conversation (Lex: none audible, B weak; DOAC uses
  music in trailers, A). Unmeasured until we can analyse real episode audio.
- BBC audience research: ~60% of viewers had trouble following speech in programmes; "percussive music and
  music with lyrics playing over the dialog were especially troublesome"; the BBC suggests lowering music
  4 dB after editing. (B, TV Technology 2013) https://www.tvtechnology.com/miscellaneous/the-importance-of-speech-intelligibility
- Listeners prefer the voice ~5.5 dB above the level needed to just understand it when the background is music
  (preferred speech-to-background ratios -6.1 to 15.6 dB across scenes; young, normal-hearing listeners only).
  (A, Tang, Fazenda & Cox, Applied Sciences 8(1):59, 2018) https://www.mdpi.com/2076-3417/8/1/59/htm
- Our bed: soft strings, cello and piano (no drums, no lyrics, matches the BBC point), set at -27 dBFS RMS and
  ducked under speech. Measured on the synthetic test: voice 15 dB above the music while he talks.
- New check (LF-MUSIC-UNDER-TALK, C): every episode now records the real speech-to-music ratio and flags it
  under 10 dB. The host asked for audible music, so the bed stays; this only guards clarity.

## What YouTube itself says (A) [Dec 18]
1. "First 30 seconds" is a named retention metric; fix the first 30 s and make it match title + thumbnail;
   move strong material earlier. https://support.google.com/youtube/answer/9314415
2. Satisfaction counts: surveys, "valued watch time", shares, likes/dislikes, not just clicks.
   https://blog.youtube/inside-youtube/on-youtubes-recommendation-system/
3. Test & Compare (up to 3 titles/thumbnails) picks the winner on WATCH TIME, not CTR.
   https://support.google.com/youtube/answer/16391400
4. Chapters: first at 00:00, at least 3, each at least 10 s, or YouTube shows none.
   https://support.google.com/youtube/answer/9884579
5. Podcast guide: chapters "non-negotiable" over 20 min; multiple angles, b-roll and name/topic graphics are
   the "best" visuals; thumbnails = expressive face + 3-5 words + same fonts/logo every time; titles lead
   with value, not "Ep. 54". https://blog.youtube/creator-and-artist-stories/the-definitive-guide-to-creating-engaging-podcast-content/
6. 700M+ hours of podcasts watched on TVs in Oct 2025 (400M a year before): text must read at 10 ft and
   stay inside a TV-safe margin (the 10 ft part is our inference, C).
   https://blog.youtube/news-and-events/podcasts-living-room-in-2025/
6b. The TV safe-area standard (day 5, A): EBU R 95 v1.1 (2017), "Safe areas for 16:9 television
   production": action safe 3.5% and graphics safe 5% in from the top, bottom and sides. At 1920x1080 that
   is 96 px left/right and 54 px top/bottom for any graphic. https://tech.ebu.ch/docs/r/r095.pdf
   What we don't know (C): how many TVs still crop a YouTube picture today; smart-TV apps may show the full
   frame. Staying inside costs almost nothing, so we follow the standard. Measured our own graphics before
   the change: 13 of 14 episode graphics sat outside it (badge 56 px, chapter cards 40 px, name 22 px).
7. MrBeast production memo (entertainment, not interviews): first minute is the most important; a
   re-engagement in minutes 1-3; "no dull moments"; endings abrupt to protect retention.
   https://simonwillison.net/2024/Sep/15/how-to-succeed-in-mrbeast-production/

## Research on cuts (A, peer-reviewed) [Dec 18]
- Film shot lengths fell from ~10 s to ~4 s and became VARIED (a 1/f pattern), not even.
  Cutting et al., Psychological Science 2010. https://news.cornell.edu/node/271563
- About 1/4 of cuts between two views of the same scene go unnoticed, ~1/3 when the cut lands on a sudden
  movement. Smith & Henderson 2008. https://bop.unibe.ch/JEMR/article/view/2264

## What makes an edit look AI-made (all C unless noted) [Dec 18]
- Cutting on a fixed timer; cutting to someone who isn't speaking or reacting; cuts mid-word.
- Silence removed so hard every breath is gone (machine-gun speech). Keep small pauses, longer after
  emotional or faith moments.
- A zoom on every sentence; Shorts-style word captions on the long form.
- Booms and stock trailer music outside the cold open.
- Cold-open bites taken out of context. For a host people trust this costs that trust, and YouTube warns about mismatch.
- AI thumbnail faces, synthetic b-roll, hype titles the episode doesn't pay off.
- Two cameras that don't match in colour.

## Where this is in the engine
See `clipengine/playbook.py` (rules LF-*) and the "Playbook check" printed after every episode render
(also in episode-made.json "playbook").
