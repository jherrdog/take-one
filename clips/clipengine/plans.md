# The four plans Claude writes

The engine does the cutting, framing, captions, music, loudness and checks. The plans say **what** to
use: which moments, in what order, with what words. All sentence ids come from `Clips/transcript.txt`
(`S0042 [12:03-12:09] text` is sentence 42). Every key not marked *required* is optional.

## 1. `Clips/moments.json`: the shorts

```json
{
  "picked_by": "claude",
  "clips": [
    {
      "start_sentence": 42, "end_sentence": 47,
      "title": "We almost cancelled the show",
      "hook": "THE NIGHT WE NEARLY QUIT",
      "caption": "Three weeks in, we almost pulled the plug. Here's what changed.",
      "hashtags": ["#podcast", "#behindthescenes"],
      "keywords": ["cancelled", "changed"],
      "emphasis": [46],
      "why": "clear stakes in the first line, payoff at 46"
    },
    {
      "start_sentence": 88, "end_sentence": 90,
      "title": "The one question we ask every guest",
      "hook": "ONE QUESTION, EVERY GUEST",
      "caption": "We ask every guest the same thing.",
      "mood": "tender"
    }
  ],
  "soundbites": [{"start_sentence": 120, "end_sentence": 120, "why": "strong single line"}]
}
```

- *required*: `start_sentence`/`end_sentence` (one continuous stretch: one whole thought), `title`,
  `caption`. `pieces` with times exist only to start or end on a word inside a sentence; pieces out of
  recording order, or that skip more than 3 s, are flagged by the plan check.
- `hook`: 3-7 words for the post title and cover, framing the clip (a number, a name or a surprise).
  It is not drawn over the video: the short has one layer of writing, the captions.
- `keywords`: 1-2 words shown in the accent color. `emphasis`: 0-2 sentence ids that get a held,
  slightly tighter frame.
- `drop_sentences`: false starts inside the range. `end_hold`: seconds to hold on the last reaction (1.0).
- `mood`: the music under the short, picked from what's said: `"lift"` (hopeful, the default), `"tension"`
  (a problem or an open question), `"tender"` (personal, quiet). Every short gets the studio's own composed
  music (YouTube-safe) that builds toward the best line and lands with the last word, about 12 dB under the
  voice ("2/3 the video, 1/3 music"). `music_db`: a +/- nudge. `music`: `"none"` to turn it off.
- `end_beat`: seconds held after the last word (0.8; the quality check fails an ending under 0.6 s). `launch`: `true` for a pre-launch promo end tag.
- `broll`: `[{"at": 44, "dur": 2.5, "video": "Raw/screen.mov"}]`: only real footage, never made-up images.
- Picking rules: makes sense to a stranger; hook in under 2 s; looking into the lens in the first
  second; start when it turns profound, stop when that thought ends; any length (6-90 s allowed,
  usually 10-45 s); best line last; no two clips overlap. Fewer, better.

## 2. `Clips/coldopen.json`: the cold open (~55-60 s, before the title)

```json
{
  "title_lines": ["The night we", "nearly quit"],
  "bites": [
    {"s": 46, "frame": "xtight", "push": true, "section": "A", "kw": {"quit": "WE NEARLY QUIT"}},
    {"s": 12, "frame": "medium", "grade": "warm", "section": "L"},
    {"s": 30, "e": 31, "frame": "wide", "grade": "warm", "section": "L"},
    {"s": 58, "frame": "tight", "grade": "mono", "section": "S", "hardcut": true},
    {"s": 61, "frame": "medium", "grade": "mono", "section": "B", "tail": 0.6},
    {"s": 77, "frame": "medium", "section": "C"},
    {"s": 102, "frame": "tight", "push": true, "section": "D"}
  ]
}
```

- `s` (and `e`) sentence ids; `from`/`to`: start or end at these words inside the sentence.
- `frame`: `wide`, `medium`, `tight`, `xtight`. `push`: slow push-in. `grade`: `warm` or `mono`.
- `section` drives the music: `A` hook, `L` who they are (warm, a laugh if there is one), `S` silence
  (the turn, the hardest line), `B` the low, `C` the rise, `D` the cliffhanger. `hardcut`: music stops dead.
- `kw`: `{"word": "BIG TEXT"}` puts big words on screen when that word is said. `boom`: low hit on/off.
  `lead`/`tail`: seconds of air before/after.
- 12-16 bites, not in story order. Never include the answer or the ending: the cold open asks, the
  episode answers. `title_lines` = the episode title, which the cold open lands on.

## 3. `Clips/episode.json`: the full episode

```json
{
  "title": "The Night We Nearly Quit",
  "title_lines": ["The night we", "nearly quit"],
  "host_role": "Host, Open Mic Lab",
  "drop_sentences": [0, 1, 2, 215],
  "chapters": [[3, "Cold open"], [18, "How it started"], [64, "The bad week"], [140, "What we changed"]],
  "emphasis": [46, 102]
}
```

- `drop_sentences`: "are we rolling?", false starts, the goodbye after the real ending. Long pauses
  are tightened automatically.
- `chapters`: `[sentence id, name]`; they become chapter cards, YouTube chapters and podcast chapters.
- `host`, `host_role`: the lower third (defaults from `studio.json`).
- `screen`: `{"sources": ["Raw/screen.mov"]}` to cut to a screen recording while it's talked about.

## 4. `Publish/publish-plan.json`: the words for every platform

```json
{
  "title": "The Night We Nearly Quit",
  "episode": 3, "season": 1,
  "description": "Three weeks into the show we almost pulled the plug. ...",
  "show_notes": "Three weeks in, we almost quit. ...",
  "tags": ["podcast", "campus", "behind the scenes"],
  "clips": {"2": {"caption": "A better caption for short 2", "skip": false}},
  "drip_order": [2, 1, 3]
}
```

- Words come from the recording. Missing words are flagged on the approval page, never invented.
- `platforms` (optional) overrides `posting.publish_to` from `studio.json` for this episode.
- `prelaunch: true`: clips point at the show ("launching soon") instead of "Full episode".
