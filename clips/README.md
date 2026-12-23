# Clip engine

One recording in. Out come:

- **3 to 5 vertical clips** (1080×1920) for Shorts, Reels and TikTok: the strongest stand-alone moments, 20 to 60 seconds each, framed on your face, with bold word-by-word captions in the show's brand and a hook title for the first few seconds.
- **A cold-open hook** (`hook-cold-open.mp4`, 16:9): the most quotable lines of the episode cut tight, big captions, a tension build under them, ending on the BUILDS APPS card. The "Diary of a CEO" open.
- **A Final Cut / Resolve timeline** (`… - edit.fcpxml`): the hook first, then the whole episode with your second camera already lined up on the lane above, and a marker on every clip and soundbite.
- **POST THESE.md**: each clip's title, caption and hashtags, ready to paste.

Everything lands in a `Clips` folder next to the recording.

## How to use it

**From Take One:** every take in *Recent takes* has a **Make clips** button. Press it. A Terminal window shows progress and the Clips folder opens when it's done. The first time, it sets itself up (ffmpeg, a private Python and the speech model). That takes a few minutes once.

**Two cameras:** record your iPhone main angle the usual way and let the second phone (30 to 45 degrees off) record on its own. Clap once on camera at the start. Afterwards, drop the second phone's video into the take folder (AirDrop is fine) and press Make clips. The engine hears the clap, lines the two cameras up to the millisecond, and cuts between angles on natural pauses. If there's only one camera, it alternates between a normal and a punched-in shot instead.

**Camera files without Take One:** put the camera files (and a separate audio file, if you recorded one) in a folder, then drag the folder onto `make-clips.sh`, or run it with the folder's path. Name the second camera's file with "side" or "angle" in it if you want to be sure which is which; otherwise the biggest file is treated as the main camera.

**From the project:** say "cut my clips" in the project. Claude reads the transcript, picks the moments itself and renders them.

## Screen recordings of the build

Record the build beforehand in Take One, talking out loud as you go, and put the take (or any screen recording) in the episode's `Screen` folder. When the episode is made, every time you talk about a moment of the build on camera, the picture cuts to it: the slow stretches fast-forward, the moment itself plays at normal speed with a push-in on what changed, a label slides in (THE ASK, THE BUG, IT WORKS…), and your voice keeps going underneath. What makes it work best: say what you're doing while you build, press ✅ Good bit when something works, and make the text big.

## Journey packs (the story of the build, ready before you record)

Every episode can have a journey pack in its `Journey` folder (`journey.json` plus `screens/`): the real steps of how that build happened, each with your own question, the real answer, the decision, and remade screens. Show HQ shows the highlights as the episode's filming flow. When the episode is made, each step lands on the line where you talk about it, in story order: chat steps animate (your message types in, the reply pops in), screens whip in and push in, and the decision slides up as THE CALL. Steps you don't mention, or that haven't happened yet, are skipped. In Final Cut they sit on their own lane with a marker per step.

## Who picks the moments

1. **Claude, in the project** (best): Claude reads the transcript and writes `moments.json`.
2. **Claude through the API**, automatically, if this Mac is signed in (`ant auth login`, or an `ANTHROPIC_API_KEY`).
3. **The built-in picker**, with no sign-in at all. It looks for strong openers, energy, and your ✅ *Good bit* markers. Decent, not as good as Claude.

Press ✅ **Good bit** (⌃⌥⌘G) while recording whenever something lands. Every picker gives those moments priority.

To change a pick, edit `Clips/moments.json` (times are seconds or `mm:ss`) and run it again with `--moments Clips/moments.json`. The transcript is kept, so a re-run only re-renders.

## Options

```
make-clips.sh <folder or video> [--count 5] [--angle2 side.mov] [--audio mic.wav]
              [--moments moments.json] [--picker builtin|claude] [--only 2,3] [--no-hook]
```

`CLIPENGINE_MODEL=small.en` makes transcription faster and a little less accurate. The default on the Mac is `large-v3-turbo`.

## What's inside

| Step | File | How |
|---|---|---|
| Line up cameras | `clipengine/sync.py` | Matches the sharp onsets (the clap, consonants) in both phones' audio |
| Transcribe | `clipengine/transcribe.py` | Whisper (faster-whisper), on this Mac, a timestamp on every word |
| Pick moments | `clipengine/moments.py` | moments.json, Claude, or the built-in scorer |
| Reframe to 9:16 | `clipengine/reframe.py` | Finds your face; locked-off shots like a camera operator, slow pans only if you move |
| Shots and angles | `clipengine/render.py` | Cuts on pauses every 4 to 8 seconds, alternating angles |
| Captions | `clipengine/captions.py` | Anton on cream with black outline, the spoken word in red, fillers ("um") dropped |
| Journey packs | `clipengine/journey.py` | Matches each step of the episode's journey pack to your line, renders the animated chat, screen and THE CALL inserts |
| Screen cut-ins | `clipengine/broll.py` | Matches what you say on camera to the screen recording (its narration, OCR, on-screen changes), speed-ramps the lead-up |
| Timeline | `clipengine/fcpxml.py` | FCPXML 1.9, checked against Apple's DTD |

Fonts: Anton and Oswald (SIL Open Font License, `fonts/OFL.txt`).

Tests: `python3 tests/selftest.py` (no model needed) and `tests/real_footage.sh` (full run on a real interview). GitHub runs both on every change. A branch's results are kept with its run for a week (**clip-engine-results**); main's go under the **clip-engine-test** release.
