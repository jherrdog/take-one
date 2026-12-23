# Runbook for Claude: "cut my clips"

**Where results go (one folder, always):** everything made for the show lands on his Mac in
`~/Movies/Pastor Who Builds Apps/`. Takes are in `Recordings/` (clips in each take's `Clips/`).
Anything made outside a take goes in `~/Movies/Pastor Who Builds Apps/<Episode name>/` with
`Raw/` (source video), `Clips/` (vertical clips, cold open, POST THESE.md, timeline) and
`Episode/` (full episode, thumbnail, srt, UPLOAD KIT.md, FCPXML). Brand pictures go in `Brand/`,
scratch work in `Leftovers - safe to delete/`. Show HQ's Files view lists this folder.

When Jeremy says "cut my clips" (or similar) in the project:

## Shoot day (an episode filmed with the PBA app's "Record with Take One")
How a real episode shoot looks on his Mac, and what the engine does with it by itself:
- `<Episode>/Raw/Take …/` is Take One's take: **screen + MV7+ mic only** (no camera). `<Episode>/Raw/cue-markers.json` is the filming viewer's log.
- The cameras are **two iPhones** (Blackmagic Camera: `A001_…`, `B001_…`). He AirDrops them; they land in `~/Downloads`.
- **Make clips** on that take (Take One's button, or `make-clips.sh "<take folder>"`): the engine finds the phone videos
  whose recording started within 30 min before / 5 min after the take (Raw first, then Downloads and the top of Movies;
  those are **moved into Raw**), A = main camera, B = second angle, Take One's mic = the sound (all lined up by sound),
  skips everything up to the clap, reads Take One's Next-cue names and the viewer's G/X marks. No phone videos yet:
  it says so and exits 3. Clips land in `<take>/Clips` and Take One copies them to `<Episode>/Clips/<take>/`.
- Full episode: run C below on **phone A's file** with `--clips <Episode>/Clips/<take>`. It finds the mic and phone B
  from that folder's `clips.json` and cuts between the phones (the medium shots go to B). The finished files are also
  copied to `<Episode>/Episode/`. The plan can live in Clips as `episode.json`; the engine's report is `episode-made.json`.
- **Episode 1 has two parts** (A today, B the reveal later): make part A with `--no-outro`, part B with `--no-open`
  (its own Clips folder, its own `episode.json` with `"part": "b"`), then
  `python3 -m clipengine.join "<A Clips>" "<B Clips>" --title "<title>"`. Each part picks its own phones and cue-log part by time.

## A. The recording is on his Mac (usual case)
1. Find the take: connected folder `~/Movies/Pastor Who Builds Apps/Recordings/` (`~/Movies/Take One` links there; newest folder with `take.json`), or the folder he names.
2. If `Clips/transcript.txt` is missing, ask him to press **Make clips** in Take One once (it transcribes and renders a first pass with the built-in picker), or run it through Remote Control: `"/Applications/Take One.app/Contents/Resources/clip-engine/make-clips.sh" "<take folder>"`.
3. Read `Clips/transcript.txt` (one sentence per line: `S0012 [mm:ss-mm:ss] text`). Pick 3 to 5 clips and 5 hook soundbites yourself, following the rules in `clipengine/moments.py` (PROMPT). Use his ✅ Good bit markers (`markers.csv`).
4. Write `Clips/moments.json`:
   ```json
   {"picked_by": "claude-thread",
    "clips": [{"story": [[12, 14], 17, 19], "context": "...", "turn": [17], "key": 19, "ask": {"...": "..."}, "title": "...", "caption": "...", "hashtags": ["#..."]}],
    "soundbites": [{"start_sentence": 40, "end_sentence": 40, "why": "..."}]}
   ```
   Every key is explained under "Shorts: the house style" below. Run `plancheck` before rendering.
5. Re-render: `make-clips.sh "<take folder>" --moments "<take folder>/Clips/moments.json"` (transcript is cached).
6. Update Show HQ's db doc `hq/main` (artifact NU6kpxxadZhkx7Ub2GroP1): on the episode, set `clips` to the list of {title, caption, hashtags, file, length, start} from `Clips/clips.json`, and `stage`.

## B. He uploaded the video to the project files
Run in the cloud container:
```bash
git clone https://github.com/jherrdog/take-one && cd take-one/clips
pip install -r requirements.txt            # opencv-python-headless must stay < 5
# speech model (Hugging Face is blocked from sessions): published on the release
id=$(gh api repos/jherrdog/take-one/releases/tags/clip-engine-test --jq '.assets[]|select(.name=="whisper-small.en.tar.gz").id')
curl -sSL -H "Authorization: Bearer $(gh auth token)" -H "Accept: application/octet-stream" \
  https://api.github.com/repos/jherrdog/take-one/releases/assets/$id | tar -xz -C /tmp
export CLIPENGINE_WHISPER_DIR=/tmp/small.en
python3 -m clipengine <upload> --out /tmp/clips --transcribe-only
# read /tmp/clips/transcript.txt, write /tmp/clips/moments.json as in A.4, then:
python3 -m clipengine <upload> --out /tmp/clips --moments /tmp/clips/moments.json
```
Copy the mp4s, `POST THESE.md` and the fcpxml to `/mnt/project-files/podcast/clips/<episode>/` and attach them. The fcpxml points at cloud paths there: he relinks in Final Cut (File › Relink Files), or render the timeline on his Mac instead.

## C. "Make it a full episode"
After A or B (transcript.json and clips exist in the Clips folder):
1. Write `coldopen.json` (see `clipengine/coldopen.py`; worked example:
   `examples-coldopen-wedding-funeral.json`): 12-16 of his real lines, about 55-60 s, NOT in
   story order. The shape: HOOK (the surprising flip, `xtight`, `kw` big text, section `A`) ->
   WHO and why we care, at their best, a laugh if there is one (`L`, `grade: warm`) -> THE TURN,
   music cut dead on the bad news (`S` + `hardcut`, `grade: mono` from here) -> THE LOW (`B`,
   then `S` for the hardest line, add `tail` so it breathes) -> THE RISE, colour back (`C`)
   -> CLIFFHANGER, the line that asks the episode's question, ideally the title (`D`).
   Never include the answer or the ending: the cold open asks, the episode answers.
   Set `title_lines` so it lands on the episode title (episode.py then skips its own card).
   Pauses over 0.6 s inside a line are cut out automatically.
2. `python3 -m clipengine.coldopen <video> --clips <Clips> --plan coldopen.json` (needs
   `fluidsynth` and the FluidR3 GM soundfont: `apt-get install fluidsynth fluid-soundfont-gm`,
   `brew install fluidsynth` on a Mac, plus `pip install mido`). Writes hook-cold-open.mp4.
3. Write `episode.json`: title, title_lines, host, host_role, drop_sentences (old intros,
   "I think I'm done now"), chapters [[sentence, title]...], emphasis [sentence ids].
4. `python3 -m clipengine.episode <video> --clips <Clips> --plan episode.json --original <Mac path of
   the camera file> --mac-dir <Mac folder>` (add `--reuse-main` to re-render only the opening,
   cards and music). Writes episode.mp4, episode.srt, episode-chapters.txt and the Final Cut timeline.
   **Screen recordings of the build** are cut in automatically (see "Screen cut-ins" below).
5. Thumbnail: made by the engine as a STORY (Jeremy, 2026-12-18: "show the problem, give the solution, tell the
   story"; he rated the old cream-panel ones 0/10). In publish-plan.json write `"thumbnail": "HERETIC?"` (one idea,
   3 words max) or `{"problem": "DAY 1", "answer": "DAY 171"}` (a split: grey and serious, then warm and smiling).
   Words add to the title, never repeat it. The publish kit checks it (3 words max, letters 14%+ of the height, a
   real face). It uses real frames only: a composite with props or graphics still has to be made by hand.
   Upload kit: title, description in his words, chapters, tags. Never invent his stories.

## Shorts: the house style (Jeremy's editing rule, 2026-12-10)
**The rule:** keep it him and the show's ethos (human, real; less preacher, more cool stuff) at the standard of the
best short-form creators. He found the first trailer shorts had "too many close-ups and weird angles" and scored them 0.7/10.
Every short renders with `clipengine/shorts.py` ("human" style, the default for one phone AND for the studio's two
phones; `"style": "cut"` brings back the old alternating cut). What it does and why:
- **One steady chest-up frame with his whole cap in it**, like a person behind a camera. No zoom change on every cut;
  a slow ~3.5% push over each thought; a held, slightly tighter frame only on the plan's `emphasis` lines.
- **Jump cuts remove dead air** (pauses over 0.42 s), but a breath stays after a finished sentence and the last line
  holds ~1 s on his reaction (`end_hold`).
- **It stands alone** (Jeremy, 2026-12-23: "it feels like every one, there's a bigger story going on that you're not
  really sure what it is... I think that should be a rule"). Each short is ONE whole story a stranger gets with no
  backstory: set-up, turn, landing. How to plan one (`moments.json`, format below):
  1. Find the famous line, then go BACK for the line that sets it up; it's often a minute earlier.
  2. List the lines in `story`, in the order he said them, leaving out asides, repeats and false starts. Never reorder,
     never join different stories, never let a cut change what he meant. Read them aloud in a row: every line must
     follow from the one before (that's what stopped the first set reading "like non sequiturs").
  3. Open on the subject: never "He said", "It", "That's". The first two seconds are the reason to stop scrolling.
  4. `context`: up to 10 plain, true words at the top left for the first 3.5-6 s ("223 days into posting a video every
     day"). It names who or where; it's a fact from the recording, not a teaser and not a repeat of his first line.
     Look at the raw picture under every line first: graphics already burned into a recording (a banner, a quoted
     comment) end up under the captions. Leave those lines out.
  5. Answer **Jeremy's five questions** in `ask`, honestly, for every short. If one can't be answered well, fix the story
     or drop it: *Would a stranger get it with no backstory? What would make me stop scrolling in the first 2 seconds?*
     (`stop`: quote the opening words) *What's the one line they'd repeat to a friend?* (`repeat`: quote it) *If I muted
     the music, would I miss it? Would I send this to someone I respect?*
  ```json
  {"title": "What if we treated everybody like Tiger Woods?", "hook": "Treat everybody like this",
   "context": "I was 17, picking up trash at the PGA Championship", "mood": "lift",
   "story": [99, {"s": 124, "from": "I'm a"}, {"s": 125, "from": "I go to volunteer", "to": "PGA Championship"},
             {"s": 135, "from": "what if"}, 140],
   "turn": [135], "key": {"s": 135, "from": "what if"}, "keywords": ["baller", "trash", "everybody"],
   "ask": {"stranger": "...", "stop": "I thought Tiger Woods was a baller.", "repeat": "what if we just treat everybody like that?",
           "music": "...", "send": "..."}}
  ```
  A `story` entry is a sentence id, `[first, last]`, or `{"s": id or [first, last], "from": "first words", "to": "last words"}`.
  `plancheck` refuses reordered lines, a missing `context`, an unanswered question, and quotes that aren't really said.
- **Captions**: Inter Bold 78 px, white with a solid dark edge, a whole phrase at a time (up to 8 words on one or two
  lines), broken where he breathes, names kept together; one `keywords` word in the brand accent; no bounce, no
  flashing. That's what Furtick, Fisher and Diary of a CEO do (measured 2026-12-23, `knowledge/shorts.md`).
  First words are on screen from frame 1. They are the only running text: `hook` is the post's title and the cover's
  words, never a box over the video.
- **Full PBA badge** top right from the first frame (x 874, y 214, 150 px: below the apps' top icons).
- **Sound**: rumble/hiss cleanup, gentle de-ess and compression, then -14 LUFS (one-pass loudnorm lands low; it's nudged).
  Voice presets (`voice`): "phone" (iPhone mic across a room) or "mv7" (the MV7+ close up; default when the sound
  comes from Take One's mic). Steady hum (the basement furnace) is found automatically in the room tone (or the
  quietest second) and notched out (`hum_notches`).
- **Music with a point** (Jeremy, 2026-12-23: "it's got to really add. It's got to build. It's got to really have a
  point"; still "2/3 the video, 1/3 music"). `clipengine/score.py` writes it to the story and plays it with real recorded
  piano, cellos, violas, violins, bass and drum (CC0, so it's safe on YouTube; `instruments/README.md`):
  sparse under the opening, something new on every `turn`, everything lets go just before the `key` line so it stands
  nearly bare, then the full harmony opens right after it and rings out. Set `turn` (1-3 sentences) and `key` (the line
  that matters most) for every short; `"mood"`: `"lift"` (hopeful, default), `"tension"` (a question left open),
  `"tender"` (personal, quiet). It sits 9 dB under his voice while he talks, measured. `"music_db"`: +/- nudge.
  `"music": "none"` only when the team asks. The gate fails music closer than 6 dB and turns it down.
- **Ending**: the last word always lands: the picture runs until his next word, then holds on the last frame while the
  music rings out (1.9 s in all; 0.8 s with no music). The gate fails an ending under 0.6 s.
- **Look** (`look`): "phone" = a touch of contrast and warmth, and a calmer wall (outside a soft head-and-shoulders
  matte from the face box, the background is desaturated to 50% and dimmed 14%; `"calm_wall": false` turns it off).
  "studio" (default with two phones) = tuned for the basement at 3300K: deep but not crushed blacks, orange left alone,
  a whisper of grain; no wall treatment (the black curtain does that job).
- **Two cameras** (the studio): camera A (eye level) is home. Long pieces split where a sentence ends; camera B
  (30-45 degrees) comes in for a new thought after ~3 s on A, never for the first line, an `emphasis` line or the last
  line (those are said into A's lens), and never runs past ~4.5 s.
- **Launch tag** (`launch`): PASTOR BUILDS APPS / NEW SHOW · LAUNCHING SOON in the caption slot after his last word.
- **B-roll** only of real things he made (`broll`: [{"at": sentence id, "dur": 2.5, "video": file}]). Never mock-ups
  or AI illustrations: they read as fake. A sharp website scroll = full-page Playwright screenshot + an eased crop.
- **Best line last** (Jefferson Fisher's rule), and the **first second must show him looking into the lens**: check the
  first frames; a look-away in the opening is a reason to start elsewhere or drop the short.
- Only the best: cut any short that wouldn't stop a stranger's scroll. Score each round 1-10 honestly against "Jeremy's
  mind is blown".
- Test: `python3 clips/tests/shorts_selftest.py`.

## The quality gate (2026-12-11): every short is checked before Jeremy sees it

`clipengine/quality.py` runs automatically on every house-style short (render.py). It measures the finished
file: talking at once / no warm-up word; stands alone (opens on its subject, a context line on screen); looking at the lens
in the first second (YuNet landmarks); no close-ups or punch-ins (face box ~30% of frame height is the house
frame, ~37%+ was the disliked punch-in); cap and face never cut off; badge never on his head; captions fit,
in the safe zone (y 200-1440), readable, off his face; -14 LUFS +-1, peaks < -1 dBTP, even short-term level,
no dead air; the full badge at start/middle/end; no flashing or black; 15-50 s; a beat after the last word.
Fails are fixed and re-rendered (up to 2 times: skip a warm-up word or a looking-away first line, frame wider,
more headroom, shorter caption lines, re-level, drop flashing b-roll) or the short goes to
`Held back by the quality check/` and out of clips.json (listed under "held_back"). Scores (1-10, Jeremy's
scale) are ESTIMATES: the checks, capped by what the footage allows (phone ~6.5; studio + MV7 + two cameras
up to 8.5). They go in clips.json "quality", POST THESE.md and READ ME FIRST.md (never over a hand-written
README: then QUALITY CHECK.md). Check finished files by hand: `python -m clipengine.quality <folder>`.
A plan can skip it with "quality": false. It can't judge whether a moment is moving: keep picking well.

## Shorts that feel alive (2026-12-10 full-pipeline test, two-camera "cut" style)
- Clips are **tight by default**: every pause over 0.3 s becomes a jump cut, and the framing alternates (wide / punch-in, or the other phone) at every cut, so it doesn't look like a skip. Typical result: 15-22% shorter. `"tight": false` on a clip turns it off.
- `"drop_sentences": [ids]` on a clip leaves out false starts ("This,", "Now,", "Like").
- `"launch": true` on a clip = pre-launch promo: a NEW SHOW · LAUNCHING SOON / PASTOR BUILDS APPS / FOLLOW @PASTORBUILDSAPPS tag over the last 4.5 s (no date until Jeremy sets one). `"pitch_reminder": true` forces the Pitch an App card.
- publish-plan.json `"prelaunch": true`: clip captions say "New show: Pastor Builds Apps, launching soon. Follow @PastorBuildsApps" instead of "Full episode: ..." (per clip: `clips: {"3": {"prelaunch": false}}`).
- Faces: YuNet (assets/face_detection_yunet_2023mar.onnx) finds him under a cap; Haar missed 84% of frames.
- Sharp shorts from 4K: the 9:16 crop of a 1440p master is only 810 px wide. Cut just the clips' ranges from the 4K original and lay them on a black full-length file (concat copy), then run the clips on that.
- Getting files to the Mac: the project-files folder stamps every picture/video/audio file it receives (a ~5.9 KB provenance box). The files still play, but **split pieces of a big file get corrupted**. gzip each piece before it goes into project files, gunzip on the Mac, and compare md5 with the cloud copy.
- publish.json paths are absolute; post.py finds the files under the episode folder wherever the kit was made.

## Pitch an App (every episode)
Every episode has a **Pitch an App** segment near the end: Jeremy reads one listener's app pitch, gives a gut call, and tries building it. **The rule (Jeremy, 2026-12-08): every pitch must be 3 sentences or less.** The engine puts it on screen by itself (`brand.PITCH_RULE`): "The rule: 3 sentences or less" under the segment card, "Pitch yours in 3 sentences or less" in the closing bar and the outro, and a PITCH AN APP / 3 SENTENCES OR LESS end card on every vertical clip whose words mention pitching (`captions.build_ass(pitch_reminder=True)` forces it). When you write `episode.json` for `python -m clipengine.episode`:
- Name that chapter with the words "Pitch an App" (for example `[212, "Pitch an App"]`). The engine then swaps the usual chapter card for the segment's own graphics: an orange PITCH AN APP card, a "Pitched by" lower third, a verdict stamp, and a "Pitch yours: pastorbuildsapps.com/pitch" bar in the last few seconds.
- Add `"pitch": {"app": "<the app's name>", "from": "<first name, town, exactly as the pitcher OK'd it>", "verdict": "BUILD IT", "verdict_sentence": <sentence id where he gives the call>}`. Every key is optional. Leave `from` out if the pitcher asked to stay anonymous, and never guess a name.
- Episode 1 has no listener pitches yet: there the segment opens the line ("pitch me an app"), so leave `from` and `verdict` out.
- Add a line to the YouTube description: "Pitch me an app in 3 sentences or less: https://pastorbuildsapps.com/pitch/"
The outro card always carries the pitch link.

## Screen cut-ins (the build, while he talks about it)
When Jeremy recorded the build beforehand, `clipengine.episode` cuts to it every time he talks about a moment of it on camera: the lead-up fast-forwards (faster through idle stretches, with a FAST-FORWARD 6X badge), the moment itself plays at normal speed with a push-in on what changed, a label (THE ASK, THE BUILD, FIRST RUN, THE BUG, THE FIX, IT WORKS) slides in, and his voice keeps going underneath.
- Where it finds the recordings: the episode's `Screen` folder (`~/Movies/Pastor Who Builds Apps/<Episode>/Screen/`, next to Raw/Clips/Episode: Take One take folders or plain video files), or `--screen <path>` (repeatable), or episode.json `"screen": {"sources": [...]}`. Recordings uploaded to the project: pass them with `--screen`. `--no-screen` turns it off.
- How it matches: what he said while recording the screen (transcribed), the words on screen (tesseract OCR, if installed), and what happens on screen (big changes, things settling after activity, his ✅ Good bit markers). Story order is preferred. A silent screen recording with no tesseract can't be matched: then pin cut-ins by hand.
- Preview without rendering the episode: `python3 -m clipengine.broll --clips <Clips> --plan episode.json --video <camera video> [--render]`. It writes `Clips/screen-inserts.json` (each cut-in with the sentence, the screen time `at`, the label, and the shared words). Check it against the transcript: drop a wrong one, fix an `at`.
- To pin them (then no automatic ones are added), copy the good ones into episode.json:
  `"screen": {"inserts": [{"sentence": 41, "end_sentence": 43, "source": "screen.mov", "at": "12:30", "label": "THE BUG"}]}`.
  `at` is the screen moment that plays at normal speed; the cut-in covers sentences 41-43 (3-16 s).
- Outputs: `Clips/screen/cut-in-NN.mp4` (also on the lane above in the Final Cut timeline; copy that folder next to the episode as `screen/`), and `screen_cut_ins` in `Clips/episode-made.json`.
- Tell Jeremy what to record (he asked): Take One while he builds, talking out loud; the ask, the build, first run, the bug, the fix, the reveal; ✅ Good bit when something works; big text, one window, Do Not Disturb.

## Filming viewer cue markers (chapters and good bits for free)
Jeremy films with the PBA app's **Filming viewer** (a Keynote-style cue deck). After the clap it logs
every beat he moves to and every G (good bit) / X (cut this) as seconds after the clap, in
`<Episode>/Raw/cue-markers.json` on the Mac (also db doc `film/<episode id>` in the PBA app artifact,
readable from the cloud with db_get). Episode 1 has two takes: part `a` (today) and part `b` (the reveal,
recorded after he watches the cut).
- `python3 -m clipengine.cues <cue-markers.json> --video <camera A> --clips <Clips> [--part a] [--plan episode.json]`
  finds the clap in camera A's sound, prints the chapters (sentence ids) and the marks as video times,
  writes `Clips/cue-marks.json`, and fills `chapters` in episode.json if it has none.
- `clipengine.episode` does the same on its own when episode.json has no `chapters` (or pass `--cues`).
- Use the good bits as strong candidates for the cold open and the vertical clips, and treat cut marks
  as lines to drop (check the transcript first). His own marks beat the built-in scorer.

## Journey packs (every episode)

Standing rule (Jeremy, 2026-12-08): any work that relates to an episode gets added to that episode's journey pack, without being asked.
- Source of truth: project files `podcast/episodes/<episode id>/journey.json` + `screens/`; Show HQ db doc `journey/<episode id>` (same steps; screens as `journey/<id>/<file>.jpg` published in the Show HQ artifact); on the Mac `~/Movies/Pastor Who Builds Apps/<Episode>/Journey/`.
- Step: `{n, id, act, date, label, highlight, question[] (his words, verbatim), answer (real reply, trimmed with …), decision, talk ([brackets] for his story), cue, screens[], status?: "waiting"}`. 6 to 8 highlights per episode, simple, things the audience relates to. Never invent his stories.
- Add a step: `python -m clipengine.journey add <journey.json> --label "..." --question "..." --answer "..." --decision "..." --cue "..." [--screen file.png] [--highlight]`, or fill a waiting step with `--fill <id>`.
- Check where steps land: `python -m clipengine.journey <journey.json> --clips <Clips>`; quick look at the pack: `--sample out.mp4 [--highlights]`.
- The episode maker finds the pack by itself (episode.json `"journey"`, or the episode's `Journey` folder); `--no-journey` turns it off. Review `Clips/journey-inserts.json`.

## Get an episode ready to post ("post it" comes later)

1. After the episode (`clipengine.episode` / `clipengine.join`) and the clips are made, write
   `<Episode>/Publish/publish-plan.json` from the transcript: title, episode number, YouTube
   `description`, Spotify `show_notes`, `tags`, and per-clip caption fixes (`clips: {"2": {...}}`).
   Use Jeremy's real words; never write "Pastor Jeremy".
2. Run `python -m clipengine.publish "<Episode>"` (on the Mac: `make-publish.sh "<Episode>"`, or the
   PBA app's episode page > Approve & post > Get it ready to post). It writes `Publish/publish.json`,
   `APPROVE AND POST.md`, the podcast MP3 (-16 LUFS, chapters, cover) and post-ready clip copies
   (stereo, -14 LUFS). Fix every red check before asking for approval.
3. Jeremy approves in the PBA app (Approve & post). That writes `Publish/approval.json` with exactly
   what may go out, the final words, and an optional go-live time.
4. Only when Jeremy then says "post it" (his words, in the project): on his Mac run
   `"$HOME/Library/Application Support/Take One/clip-engine-env/bin/python" -m clipengine.post "<Episode>"`
   from `/Applications/Take One.app/Contents/Resources/clip-engine` (`--dry-run` first to check). It posts
   only approval.json's items through Upload-Post (YouTube, Shorts, TikTok, Instagram + Facebook, X) and
   records each link in `posted`, so a re-run never posts twice. Spotify has no upload API: Jeremy drags
   the episode into Spotify for Creators (Claude fills the words). No approval.json, or an item not in
   it: don't post it. `--rehearsal` = the YouTube episode only, as Private.

## Make everything on the Mac (2026-12-10)

The Mac now runs the whole pipeline itself. Take One installs a background helper on every launch
(`install-watch.sh`, LaunchAgent `com.pastorbuildsapps.autopickup`, log `~/Library/Logs/Take One helper.log`).

1. Jeremy AirDrops the phone video (it lands in ~/Downloads). The helper files it into the Raw folder of the
   episode the PBA app last sent to Take One ("Record with Take One"), and makes the transcript.
2. With `"auto_plans": true` (studio.json) the Mac's own `claude` command writes the four plans right away
   (`clipengine/plans.py`; its rules are `clipengine/plans.md`: change a plan's format there too). They're checked
   against the transcript with `plancheck`, sent back up to twice, and a short that still can't stand alone is
   left out. A plan that already exists is never touched. Then it carries on with step 4.
   If Claude can't (signed out, limit reached, bad plans) it pings why, writes `<Episode>/WAITING FOR CLAUDE.md` and
   `run-status.json` (`state: waiting, waiting_for: plans, missing: [...]`), and tries again half an hour later, 3 times.
3. **"Make the plans for <Episode>"** = a thread stages `<Episode>/Clips/transcript.json` (+ .txt) from the Mac,
   writes the four plans exactly as in this runbook: `Clips/moments.json` (shorts; tight, launch tag while
   prelaunch), `Clips/coldopen.json`, `Clips/episode.json`, `Publish/publish-plan.json` (put `"drip_order"` in it
   for the default short order), and commits them into the episode folder with device_commit_files.
4. Within 10 minutes the helper sees them and makes shorts, cold open, episode, thumbnail and publish kit,
   then pings "Ready to approve". Changing one plan later re-makes only what depends on it.
5. By hand: `make-everything.sh "<Episode folder>"` (bundled in Take One) or `python -m clipengine.run`.

Approve & post can drip the shorts (one every N hours from a start time, in an order); `clipengine.post`
reads `drip` from approval.json. Nothing posts without Jeremy's "post it".

## Before writing any plan: read the editing knowledge base

`clips/knowledge/` is what the daily study of top studio podcasts and of YouTube/TikTok/Instagram research
found (longform.md, shorts.md, log.md), each finding labelled A (documented), B (second-hand) or C (our
guess), with its source. Write moments.json, coldopen.json and episode.json with it in mind, and never
against Jeremy's own rule ("keep it me": human, real, not AI-looking). The rules as data and their checks
are in `clipengine/playbook.py` (`python -m clipengine.playbook --rules`). After every episode render a
"Playbook check" is printed and saved in `episode-made.json` ("playbook"): cold-open length, talk by 2:00,
YouTube chapter rules (fixed automatically), shot-length variety, longest hold on one camera, and whether
the cold open says the title's words.

## Check the shorts plan before rendering

After writing `Clips/moments.json`, run `python -m clipengine.plancheck "<Episode folder>"` (seconds).
It measures what the quality gate scores later: length after cuts, a warm-up first word ("But", "So"),
headline words said in the first 2 s, a natural pause after the last word, and whether the batch
all shares one template (same headline opener, same length). Fix what it lists
(different start/end sentence, or `pieces` with times to start on a word) before the long render.
`clipengine.run` also prints it into run.log before the shorts step.
