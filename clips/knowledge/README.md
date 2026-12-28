# Editing knowledge base

What the clip engine knows about editing, where each piece of knowledge came from, and how sure we are.
Built by a 10-day daily study (Dec 18-28, 2026): long-form at 10 AM ET, shorts at 11 AM ET.

Files:
- `longform.md`  what top studio video podcasts do, and what YouTube has shown works for long videos
- `shorts.md`    what works in vertical short clips (YouTube Shorts, TikTok, Reels) for podcast/talking-head
- `log.md`       one entry per study day: what was learned, what changed in the code, what is still a guess

How sure we are (every finding carries one label):
- **A** = documented: the platform itself, the show's own team, or peer-reviewed research. Source linked.
- **B** = reported by a credible second-hand source (interview, breakdown, industry study). Source linked.
- **C** = our own inference or observation. A guess until footage or analytics prove it.

Where it lives in the code: `clipengine/playbook.py` holds the rules as data (value, label, source) and the
checks that run on every finished episode and every shorts plan. Engine settings that came from this study
cite the rule id (e.g. `LF-PACE-VARY`) in a comment, so a rule can be traced from the code back to here.

The show's own rule wins over any finding: "keep it me". Human, real, curious; never AI-looking, no flashy
gadgets, clean sturdy graphics, the full show badge in the corner. We borrow what the great ones do only
where it fits that.

When the show's own analytics arrive (retention graphs, "stayed to watch"), they outrank everything here:
they are the only data about its audience.

## What the 10 days built (summary, 2026-12-28)

25 rules in `clipengine/playbook.py`: 15 documented (A), 8 second-hand (B), 2 our guess (C). Every rule
carries its source. Checks run by themselves after every episode ("Playbook check") and every short
(plan check + quality gate); none of them blocks a render on its own except the shorts quality gate's
existing blocking checks.

Long form, measured or documented:
- Talk starts by ~2:30: 18 episodes of 5 top shows (Lex Fridman, DOAC, Huberman Lab, Lenny's Podcast,
  Modern Wisdom) measured from their published chapters; median 2:12; warn past 3:00.
- Cold open 35-120 s (measured on Lex and Lenny, DOAC's team's own numbers); a check of the cold-open plan
  before it renders (bite count, first bite length, ends on a full stop).
- Chapters: first at 0:00, 3+, 10 s apart (YouTube), one every ~4-12 min, names up to 11 words (two styles
  measured: short topics, plain questions); chapter list fixed automatically.
- Shot lengths vary instead of a fixed timer (film research); no single framing held for minutes (bug fixed).
- Music under the talk measured: voice 10 dB+ above the bed.
- Every graphic measured inside the TV-safe area (EBU R 95), the badge included.
- Guest episodes: a camera switcher (cut to the talker, no cuts for "yeah", 2 s minimum, cutaways in long
  answers). Tested on synthetic audio only; wired into the render once a real two-person recording exists.

Shorts:
- Safe zones from the platforms (captions clear of the like/comment column), caption size (BBC), line
  breaks at natural phrases (Netflix), opener check (no warm-up sentence), length 6-90 s with the
  over-1-minute copyright-claim note, every posting platform's length and file-size caps checked before
  upload, and the one step YouTube allows only by hand (a Short's Related video link) named after posting.

Still a guess or not measured (needs the host's Mac or real footage): real shot lengths and audio of top
shows (YouTube is blocked from the cloud), caption height and badge on real phone screenshots, the guest
switcher on a real recording. The show's own analytics will outrank all of this once they exist.
