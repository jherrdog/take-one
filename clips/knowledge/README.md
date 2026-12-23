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
