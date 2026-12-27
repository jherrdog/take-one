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
- Ours: Inter Bold 90 px of 1920 = 4.7%, just above BBC's range on purpose (2-4 word pages, not subtitle
  lines; C). **Kept.** The quality check now reads the real size from the captions file and warns under
  3.9% (75 px). The EU 1 s minimum is not adopted: word-synced pages would lag the voice (same reason as day 4).

## Speaking pace after pause cuts (day 6, 2026-12-23)
- Question: our shorts cut pauses over 0.42 s (keeping a breath after sentences). Is there evidence on a pace
  that is too fast?
- Chen et al. 2024, Educational Psychology Review (A, 4 experiments, ~200 students each): lecture comprehension
  held up to 2x playback (audio-only 2.5x not significantly worse); the authors still advise not past 2x.
  https://link.springer.com/article/10.1007/s10648-024-09917-7
- Zhou et al. 2024, Speech Prosody (A, one study): teachers speaking slower were liked slightly more
  (driven by male students); clips averaged 3.71 syllables/s, pauses over 200 ms excluded.
  https://discovery.ucl.ac.uk/id/eprint/10199389/1/zhou24b_speechprosody.pdf
- Verdict: no change. Pause-cutting can't come near a comprehension limit, and the liking effect is small
  and mixed. Kept: breath after a sentence, ~1 s end beat. No pace rule added (evidence too weak to build on).
- Not covered here on purpose: the five questions for every short (stranger gets it, stop in 2 s, a line
  they'd repeat, music missed if muted, send it to someone you respect): built in PR 37.

## Length limits and the 1-minute line (day 7, 2026-12-24)
- YouTube Shorts: up to 3 min, square or vertical (A, since Oct 2024). A Short over 1 min with any active
  copyright claim is blocked worldwide and not monetized until resolved; 1 min or less: unchanged.
  Songs: most usable up to 90 s in a 3-min Short. https://support.google.com/youtube/answer/15424877
- Instagram Reels 3 min (Jan 2025, reported); Bluesky 3 min (Mar 2025), later 10 min (B, tech press).
  https://techcrunch.com/2025/03/10/bluesky-now-lets-users-upload-videos-that-are-up-to-3-minutes-long/embed/
- Ours: one whole thought, 6-90 s (held back outside). 90 s fits every platform we post to (C: X's free-account
  limit is longer; not re-checked today). Changed: over 60 s the quality report adds a plain note about the
  claim block (rule SH-OVER-60). Not a fail: our music is generated, so a claim would be a false match.

## Platform caps re-checked (day 8, 2026-12-25)
- X: 140 s without Premium (A: help.x.com/en/using-x/premium-longer-videos). Our 90 s max fits.
- Bluesky: 10 min and 300 MB since late Aug 2026 (B: AndroidHeadlines, 2026-08-27, quoting Bluesky's post).
  https://www.androidheadlines.com/2026/08/blueskys-new-10-minute-video-limit-is-a-direct-shot-at-tiktok.html
- The posting kit already flagged a clip longer than a platform allows (publish.PLATFORMS max_s). Changed:
  Bluesky's cap 180 -> 600 s, and a file-size cap (Bluesky 300 MB) is now checked too, so an upload that
  would fail is flagged in the kit first instead of failing at post time.

## From a short to the full episode (day 9, 2026-12-26)
- YouTube "Related video" (A): a tap-through link under the channel handle in the Shorts player, to one of
  your own videos (public or unlisted; needs advanced features). Set in YouTube Studio > Content > the Short
  after upload. https://support.google.com/youtube/answer/14075157
- No API is documented for it (A: the help page names only Studio; C: the Data API has no such field as far
  as we know). Links in Shorts descriptions have not been clickable since 2023 (B, Search Engine Journal).
- Changed: posting a Short now ends with "One step by hand: set Related video to the full episode" in plain
  words (post.py, rule SH-RELATED-VIDEO), instead of leaving the best route to the episode unset.
  Faster later (needs Jeremy's OK): the built-in browser could set it in Studio after each post.

## TikTok's paid program and length (day 10, 2026-12-27)
- TikTok Creator Rewards Program (A, TikTok newsroom, Mar 2024): pays only for original videos over 1 minute;
  18+, 10K followers, 100K views in 30 days. Paid on originality, play duration (watch time, finish rate),
  search value (matches popular searches) and engagement.
  https://newsroom.tiktok.com/introducing-the-new-creator-rewards-program?lang=en
- For us (C): not a reason to stretch a thought past where it ends (the host's rule: don't force the time).
  When a thought is naturally over 60 s, TikTok can pay for it once the account qualifies. "Search value"
  supports plain, searchable words in the post caption (what the clip is about), not hashtag piles.
- Changed: nothing in the code today. Our 6-90 s one-thought range already allows 60+ s clips.

## Where this is in the engine
`clipengine/playbook.py` rules SH-*; `clipengine.plancheck` checks each plan against them before rendering;
the quality gate checks the finished file.
