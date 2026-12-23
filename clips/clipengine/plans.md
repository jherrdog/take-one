# The four plans Claude writes

The engine does the cutting, framing, captions, music, loudness and checks. The plans say **what** to
use: which moments, in what order, with what words. All sentence ids come from `Clips/transcript.txt`
(`S0042 [12:03-12:09] text` is sentence 42). Every key not marked *required* is optional.

## 1. `Clips/moments.json`: the shorts

```json
{
  "clips": [
    {
      "title": "What if we treated everybody like that?",
      "hook": "Treat everybody like this",
      "caption": "I was 17, picking up trash, and I learned the thing I still use every day.",
      "hashtags": ["#podcast", "#kindness"],
      "context": "I was 17, picking up trash at a golf championship",
      "story": [99, {"s": 124, "from": "I'm a"}, {"s": 125, "from": "I go to volunteer", "to": "golf championship"},
                {"s": 135, "from": "what if"}, [138, 140]],
      "turn": [135], "key": {"s": 135, "from": "what if"},
      "mood": "lift",
      "keywords": ["trash", "everybody"],
      "ask": {"stranger": "Yes: the first line and the context say who and where.",
              "stop": "I thought he was the coolest man alive.",
              "repeat": "what if we just treat everybody like that?",
              "music": "Yes: it opens up right after the key line.",
              "send": "Yes: it's a true story with something to do tomorrow."}
    }
  ]
}
```

About 5 shorts; fewer, better. **Each one stands alone**: one whole story a stranger gets with no backstory:
set-up, turn, landing. How to plan one:

1. Find the famous line, then go BACK for the line that sets it up; it's often a minute earlier.
2. List the lines in `story`, in the order they were said, leaving out asides, repeats and false starts. Never
   reorder, never join different stories, never let a cut change what the speaker meant. Read them in a row:
   every line must follow from the one before.
3. Open on the subject: never "He said", "It", "That's". The first two seconds are the reason to stop scrolling.
4. End on the line that lands: the end of a sentence, never mid-thought, best where the speaker pauses.
5. Answer the five questions in `ask`, honestly. If one can't be answered well, fix the story or drop the short.

- *required*: `title`, `caption`, `story`, `context`, `turn`, `key`, `mood`, `ask`.
- `story` entries: a sentence id, `[first, last]`, or `{"s": id or [first, last], "from": "first words", "to": "last
  words"}` to use part of one. `from` and `to` are exact words from that sentence.
- `context`: up to 10 plain, true words on screen for the first few seconds ("223 days into posting a video every
  day"). It names who or where; a fact from the recording, not a teaser and not a repeat of the first line.
- `ask`: `stranger` (would a stranger get it with no backstory?), `stop` (what makes them stop scrolling in the first
  2 seconds: quote the short's opening words exactly), `repeat` (the one line they'd repeat to a friend: quote it
  exactly, from inside this short), `music` (if it were muted, would you miss it?), `send` (would you send this to
  someone you respect?).
- The music is written to the story: something new on every `turn` (1-3 sentence ids), it lets go just before the
  `key` line (the one that matters most) and opens up right after. `mood`: `"lift"` (hopeful, the default),
  `"tension"` (a question left open), `"tender"` (personal, quiet).
- `hook`: 3-7 words for the post title and cover; never drawn over the video, never more than was said. Vary how
  the hooks open.
- `keywords`: a few words shown in the accent color. `emphasis`: 0-2 sentence ids that get a held, slightly
  tighter frame.
- Any length the story needs (6-90 s allowed, usually 15-50 s). No two clips overlap.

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
