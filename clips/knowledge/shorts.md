# Shorts: what works, and what is proven

Labels: **A** documented, **B** credible second-hand, **C** our inference (see README). Day it was added in brackets.
Earlier creator study (Dec 10, before this knowledge base): Wes Huff, Riley Brown, Jefferson Fisher; lessons
already in shorts.py (claim in the first 1.5 s, best line last, two-camera angle rules).

## Gaps [Dec 18]
- We could not watch videos frame by frame on day 1, so per-creator caption sizes, cut rates and fonts are
  mostly unmeasured (C). Later days measure real clips.
- Vendor studies (OpusClip, Submagic, Cut.Pro) sell clipping tools: correlational, biased. Flagged each time.

## What the platforms say (A) [Dec 18]
**YouTube Shorts**
- Since 2025-03-31 a "view" counts every start/replay; "engaged views" = stayed past the first seconds,
  NOT counting loops. "Stayed to watch" = share who didn't swipe away. So loops don't help; the first
  seconds decide. https://support.google.com/youtube/answer/12220281 ,
  https://techcrunch.com/2025/03/26/youtube-is-changing-how-youtube-shorts-views-are-counted
- Shorts up to 3 min since 2024-10-15. No length gets a boost; posting volume and time of day don't rank;
  custom thumbnails mostly aren't seen; new Shorts go to a "seed audience" first (Todd Sherman, 2023-08-25).
  https://techcrunch.com/2023/08/25/youtube-demystifies-the-shorts-algorithm-views-and-answers-other-creator-questions/
- "Inauthentic content" policy (2025-07-15): mass-produced, template-like content is demonetized; reused
  content needs real commentary/editing. -> vary hooks and structure across a batch.
  https://www.socialmediatoday.com/news/youtube-clarifies-monetization-update-inauthentic-repeated-content/752892/
- YouTube blog 2025-08-04: authenticity and a real personal story beat a manufactured persona.
  https://blog.youtube/creator-and-artist-stories/five-tips-to-master-shorts/

**TikTok**
- Finishing a video is "a strong indicator of interest"; follower count isn't a direct factor (2020-06-18).
  https://newsroom.tiktok.com/how-tiktok-recommends-videos-for-you/
- Ads guidance: proposition in the first 3 s, hook within 6 s, on-screen text 5-10 words/s, keep text in the
  UI safe zone. https://ads.tiktok.com/help/article/creative-best-practices
- Creator Rewards pays only for videos over 1 minute (2024-03-18).
  https://newsroom.tiktok.com/introducing-the-new-creator-rewards-program

**Instagram Reels**
- Top three ranking signals: watch time, likes, sends (sends matter most for new viewers). Mosseri, Jan 2025.
  https://www.socialmediatoday.com/news/instagram-shares-algorithm-2025/738034/
- "The first three seconds of a reel are super important"; put text on screen (sound-off viewers).
  Mosseri, 2025-03. https://www.inman.com/2025/03/07/head-of-instagram-reveals-secrets-to-social-media-success/
- Originality: only the original is recommended; other apps' watermarks are suppressed; your OWN logo is
  fine (Mosseri 2024-10-23). -> the show badge is safe; never export with another app's mark.
  https://creators.instagram.com/blog/recommendations-and-originality

## Studies (B) [Dec 18]
- Emplifi, 10,110 Facebook Reels (2026-03): human speech in the first 3 s ~25% better 10-second retention
  than music; a person visible in the first 3 s ~10% better; loops raised replays only for clips <= 7 s.
  https://socialmediatoday.com/news/human-speech-and-presence-help-drive-reels-engagement/815381
- Subtitles at 12, 16, 20 characters/second: no difference in comprehension or enjoyment; 12 cps caused
  the most re-reading (Szarkowska & Gerber-Moron, PLoS ONE 2018). https://pmc.ncbi.nlm.nih.gov/articles/PMC6007935
- TikTok x VidMob ads data (2020): strong emotion at the open = 1.7x 6-second view rate. Ads only.
- OpusClip, 13.5M clips (vendor, 2026-04): viral-tier median length 41 s vs 50 s overall; 80% burn captions.
  https://www.opus.pro/blog/anatomy-of-a-viral-tiktok-2026

## Creators [Dec 18]
- **Jefferson Fisher** (closest proven match to "raw, honest, human"): phone in his car, unscripted, three
  points, aims for ~45-50 s, cuts opening fluff ("I get this question all the time"), states the topic and
  first point at once. (B, 2025-06-26) https://nathanbarry.com/how-jefferson-fisher-built-6m-followers-in-40-minutes-a-day-083/
- **Riley Brown**: AI-written short scripts "didn't sound like him", so he didn't post them. (B, 2026-04-28)
  https://creatorscience.com/podcast/riley-brown/
- **Diary of a CEO**: separate clips channel; constant testing team. (B)
- **Hormozi captions**: 4-6 words over 2 lines, ~15 characters a line, keyword colour. We borrow the line
  breaking and the one-keyword colour only; his pop/emoji look is off-brand for us. (B) Submagic tutorial.
- Clip-channel advice: lead with the strongest line, keep some fumbles (over-editing reads fake), simple
  captions with a brand-colour keyword. (B, B2B Growth podcast 2024-09-24)

## Safe zones: where the apps' buttons cover the video [Dec 19]
- **No app publishes an organic (non-ad) safe zone.** TikTok publishes safe-zone files for ads only; YouTube
  publishes only the 1080x1920 size; Meta's numbers sit in its ads guide. (A, as a fact about what exists)
- Meta (ads guide, Reels): leave ~14% top, 35% bottom, 6% each side free of text and logos. (A, ads)
  https://www.facebook.com/business/ads-guide/update/image/instagram-reels
- TikTok's own ad safe-zone file, scaled to 1080x1920: 240 px top, 660 px bottom, 120 px sides, and 300 px on
  the right from y=840 down (the like/comment/share column). (A file, B scaling)
  https://clear-cortex.com/insights/tiktok-safe-zones
- YouTube Shorts (third-party measurements, they disagree): top 120-288 px, bottom 300-480 px, right 96-162 px.
  (B) https://contentbanks.com/youtube-shorts-safe-zone/
- Our layout (1080x1920): caption centre y=1335, the badge at x 874-1024, y 214-364.
  - Captions were up to 880 px wide, so a centred line reached x=980, under the right-hand buttons on Shorts and
    TikTok. **Fixed:** max width 756 px (clear of a 162 px column); wider pages go on two lines; the quality
    gate flags any line that still runs under the buttons.
  - Caption bottom stays above y=1440 (YouTube's cautious figure). It is inside Meta's and TikTok's AD bottom
    zones, which are larger than the organic overlays. Left as is: moving captions up would put them over the
    chest/face in the house frame. To verify on real phones (open question).
  - The badge top (y=214) is inside YouTube's cautious top band (288) and Meta's 14% (269), near the camera/
    search icons. Not moved: the evidence is ad zones and disagreeing measurements. To verify with real
    phone screenshots of a posted short.

## Openers: the first sentence [Dec 20]
- OpusClip hook data (n=34,635 clips, 7-day views on TikTok + Shorts, Jan-Mar 2026, vendor): "project &
  product showcase" openers average 6,037 views, ~2x the lowest type; **story-setup openers ("Let me tell you
  about the time I...") rank lowest**. Only the top figure is published. (B, vendor)
  https://www.opus.pro/blog/anatomy-of-a-viral-tiktok-2026
- Same source, length: 1,449 public TikToks, viral-tier median 41 s vs 50 s overall; viral p90 179 s. (B)
- Matches Jefferson Fisher (cuts "I get this question all the time", states the point first, B) and TikTok's
  "introduce your proposition in the first 3 seconds" (A).
- For a host (C): the strongest openers are results in their own words ("Someone just paid me $7,500",
  "I built this in a week"). A story is fine, but start the short at the point the story makes, not its set-up.
- In the engine: plancheck flags set-up/throat-clearing phrases in the first 3 s and notes when a short opens
  on a number or result (rule SH-OPENER). A warning, never a block: the moment can still be right.

## Caption timing and line breaks [Dec 21]
- Netflix English (USA) timed-text guide (A, professional subtitle standard): 42 characters a line, 2 lines
  max, one line unless it doesn't fit; adults up to 20 characters/second (children 17); each subtitle 5/6 s to
  7 s. Break after punctuation, before conjunctions and prepositions; never split an article from its noun,
  a first name from a last name, or a verb from its pronoun/auxiliary/negation.
  https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-USA-Timed-Text-Style-Guide
- Short-form captions are a different job (C): they follow the voice word by word, 2-4 words a page, and most
  viewers also hear the speaker. So we keep our faster pages (min 0.5 s), but take the line-break rules as they are.
- **Changed:** two-line caption pages and headlines now break at the natural place: before "in", "to", "and",
  after a comma; never "the | app" or "my | wife". Rule SH-LINE-BREAKS.
- Not changed: page speed. Our quality gate already flags pages that flash by (<0.45 s or >6.5 words/s).
  Netflix's 20 cps / 5/6 s would make word-synced captions lag the voice. Revisit with real viewer data.

## What looks AI-made or cheap (C unless noted) [Dec 18]
- Word-by-word pop captions, bounce, emoji, rainbow keywords (the auto-clipper look).
- Jittery face tracking, punch-ins every 2-3 s, wrong speaker in frame, cutting to a listener's "mm-hmm".
- Starting on "and so..." or ending mid-sentence (cut on silence, not meaning).
- Stock/AI b-roll matched to keywords; whooshes and risers; generic music under talk.
- A batch where every short has the same shape and headline pattern (also a policy risk, A).
- Every breath scrubbed out. Keep ~0.2-0.35 s natural pauses.

## Caption size (day 5, 2026-12-22)
- BBC subtitle guidelines (A): font sized to a line height of 3.9-4.5% of the frame height for vertical 9:16
  video (7-8% for 16:9); on small phones show it at the authored size, unscaled.
  https://bbc.github.io/subtitle-guidelines/ (the site did not load from here; read via published copies of it)
- EU Publications Office caption rules (A, for their own videos): max 2 lines, 32 characters a line,
  ~0.3 s a word, never under 1 s a caption. https://op.europa.eu/documents/d/accessibility/accessible-publishing-captions-requirements
- Xbox accessibility guideline 101 (A, games): text at least 26 px at 1080p on a TV. Not about phones.
- Ours: Inter Bold 78 px of 1920 = 4.1% since Dec 23 (whole phrases on one or two lines; it was 90 px). The quality check now reads the real size from the captions file and warns under
  3.9% (75 px). The EU 1 s minimum is not adopted: word-synced pages would lag the voice (same reason as day 4).

## What the best podcast shorts do: context, words, music (7 watched and measured) [Dec 23]
Played in a browser and measured (picture frame by frame, sound level by level), not heard by ear. n = 7, so B at most.
- **Jefferson Fisher, "How to Respond to Disrespect" (1.5M views):** names the topic in his first words; one white title
  box says it too, then goes. Two-line sentence-case captions, 4-6 words. Ends by restating the topic. No music.
- **Modern Wisdom, "The Time Jordan Peterson Gave The Best Life Advice" (5.7M):** opens on a sentence that sets the scene
  ("The first time I ever went to see Peterson talk live, he got asked this question"). Music all the way, ~6-10 dB
  under the voice. "Biggest Bank Robbery" (12M): the same bed.
- **Steven Furtick (3 shorts, 1-1.7M):** whole-phrase white captions, mid-chest, no boxes or pops. Music: none in one;
  a bed in one; in the third nothing for ~34 s, then the level rises for the second half (we read it as music coming in
  at the turn: C).
- **Diary of a CEO, "Be kind always" (665K):** 2-4 word captions, show wordmark, no music. A frame study of three more:
  the title banner is gone by ~5.5 s and the payoff lands at 55-69% of the length (B).
- **Trailer editors:** layers come in one at a time; silence on the key line; the accent goes right AFTER it (B).
What we took from it: SH-STAND-ALONE (set the scene, one short line on screen, then gone), whole-phrase captions,
SH-MUSIC-POINT. What we didn't take: no music at all (the host wants music that earns its place).
Sources: writepanda.ai/blog/how-diary-of-a-ceo-edits-podcast-clips ; mediastrategylab.com/blog/podcast-clips-that-grow-your-show ;
duendesounds.com/trailer-style-editing-techniques ; kometmedia.com/blogs/tips-for-editing-podcast-clips-that-travel

## Where this is in the engine
`clipengine/playbook.py` rules SH-*; `clipengine.plancheck` checks each plan against them before rendering;
the quality gate checks the finished file.
