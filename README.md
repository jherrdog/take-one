# Take One

A native Mac screen recorder built for **Pastor Builds Apps**. It records your screen, camera, mic and Mac sound as **separate, perfectly lined-up files**, lets you drop markers with hotkeys while you work, and hands the whole take to Final Cut Pro or DaVinci Resolve as a ready-made timeline.

![icon](Resources/AppIcon.png)

## What a take looks like

Every recording is a folder in `~/Movies/Pastor Who Builds Apps/Recordings/` (`~/Movies/Take One` is a link to it), next to everything else made for the show:

```
Take 2026-12-04 21.30.05/
├── screen.mov          your screen at full Retina resolution, constant 60 fps (HEVC or ProRes)
├── camera.mov          your camera, 1080p
├── mic.wav             your voice, 48 kHz / 24-bit, its own track
├── system-audio.wav    Mac sound (app sounds, videos you play), its own track
├── Take ….fcpxml       the timeline: double-click to open in Final Cut Pro
├── markers.csv         every marker with its timecode
├── preview.mp4         screen + camera bubble + audio in one file, for a quick look or rough share
└── take.json           details Take One uses for its list
```

All files start at the exact same instant (the end of the 3-2-1 countdown) and end at the exact same instant, so they line up in any editor with no manual syncing.

## Using it

1. Pick **Whole display** or **One window**, your camera and your mic.
2. Hit **Record** (or press **⌃⌥⌘R** from any app). A 3-2-1 countdown appears, then you're rolling.
3. While you work, drop markers from anywhere:
   - **⌃⌥⌘G**  ✅ Good bit
   - **⌃⌥⌘X**  ✂️ Cut this
   - **⌃⌥⌘M**  📍 Marker
4. Press **⌃⌥⌘R** again (or the menu bar icon) to stop.
5. In **Recent takes**, click **Open in editor**.

Take One's own windows (the app, the countdown, the marker pop-ups) are never in the recording.

### In Final Cut Pro
Double-click the `.fcpxml` (or use **Open in editor**). You get an event and project with the screen on the main storyline, the camera already placed as a bubble in the bottom-right, the mic and Mac sound as connected audio. Markers show on the screen clip: **Good bit** is a green (completed to-do) marker, **Cut this** is a red (to-do) marker, plain markers are blue.

### In DaVinci Resolve
**File › Import › Timeline…** and pick the `.fcpxml` in the take folder. Media, tracks and markers come in together.

### Premiere Pro or anything else
Drag the files into your project and line them all up at zero. They're already in sync. `markers.csv` lists every marker's timecode.

### Recording an episode from the PBA app

On an episode's page in the PBA app, press **Record with Take One**. Take One opens set up for that episode: takes save to the episode's `Raw` folder, the episode's cues show above the preview (**Next cue** moves on and, while recording, marks the spot), and when you stop, the clips are made and copied into the episode's `Clips` folder, where the PBA app lists them. **Done with this episode** puts the save folder back.

The handoff is a small file, `~/Library/Application Support/Take One/episode.json`, which Take One reads and removes when it opens or comes to the front.

## Install

### Easiest: one line, once
Open **Terminal**, paste this and press Return:
```
curl -fsSL https://raw.githubusercontent.com/jherrdog/take-one/main/scripts/update.sh | bash
```
It downloads the latest build, puts **Take One** in Applications and opens it. That's the last time you install it.

### Updates are automatic
Take One updates itself. Every change merged here builds a new release; Take One notices within a couple of hours (or when you bring it to the front), downloads it in the background, and swaps it in at a quiet moment: never while you're recording, saving, or set up for an episode, and only while you're in another app (or when you quit). It reopens behind your other windows with your settings, takes and permissions kept. The build number and update status sit at the bottom left of the window; the menu bar menu has **Check for updates**.

How permissions survive: macOS remembers screen, camera and mic permission by who signed the app. The first time it runs, the updater makes a signing key on your Mac (kept in its own keychain in `~/Library/Application Support/Take One`, never uploaded) and signs every update with it, so macOS sees the same app every time.

### Or build it yourself (no Xcode needed)
1. In Terminal: `xcode-select --install` and click **Install** (Apple's free command line tools, a few minutes).
2. Download this repo (green **Code** button › **Download ZIP**) and unzip it.
3. In Terminal, `cd` into the folder and run `./build.sh install`.

### First launch: permissions
macOS will ask for **Camera**, **Microphone** and **Screen & System Audio Recording**. Allow all three. For screen recording, macOS sends you to **System Settings › Privacy & Security › Screen & System Audio Recording**: turn on **Take One**, then quit and reopen it.

You allow these once. Updates are signed with the same key on your Mac, so they don't ask again.

## Settings worth knowing

- **Frame rate**: 60 fps (smooth scrolling and typing) or 30 fps (smaller files).
- **Quality**: HEVC (small files, great quality) or ProRes 422 LT (huge files, the smoothest scrubbing while editing).
- **Record Mac sound**: on by default. Turn it off if you only want your voice.
- **Combined preview.mp4**: on by default. Takes a little while after each recording.

## How it works (for the curious)

- **Screen**: ScreenCaptureKit at native pixel resolution, written by a timer at a steady frame rate (editors like constant frame rate much better than the variable rate most recorders produce).
- **Camera & mic**: one AVCaptureSession. Timestamps are converted to the Mac's master clock so they match the screen.
- **Audio sync**: each audio file is padded or trimmed so it starts exactly at zero, and small drift between the mic's clock and the Mac's clock is corrected as it records (stays within about 15 ms on long takes).
- **Timeline**: FCPXML 1.9, checked against Apple's DTD on every build.
- **Hotkeys**: system-wide, no Accessibility permission needed.

## Building on the server

Every push to `main` builds a universal (Apple Silicon + Intel) app on GitHub's Mac build server, validates the FCPXML output, and publishes it as the `latest` release.
