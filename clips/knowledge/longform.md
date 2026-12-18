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

**Diary of a CEO (Flight Story)** - the most documented, and Jeremy's favourite.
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
- Cold-open bites taken out of context. For a pastor this costs trust, and YouTube warns about mismatch.
- AI thumbnail faces, synthetic b-roll, hype titles the episode doesn't pay off.
- Two cameras that don't match in colour.

## Where this is in the engine
See `clipengine/playbook.py` (rules LF-*) and the "Playbook check" printed after every episode render
(also in episode-made.json "playbook").
