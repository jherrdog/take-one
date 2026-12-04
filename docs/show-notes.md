# Show notes: "I built my own screen recorder"

Raw notes from building Take One, for a possible episode. These are facts about the build; the story and the "why it matters" are yours to tell.

## The ask
Late at night, Jeremy asked Claude: *"Can you build me software to perfectly record my Mac screen and perfectly connect it to the video editing, let's build that app."*

## What "perfectly" turned into
- Screen, camera, mic and Mac sound recorded as **separate files**, not baked together, so the edit stays flexible.
- Every file starts and stops at the **exact same instant**, so nothing needs syncing by hand.
- **Markers while recording** via hotkeys from any app: "Good bit", "Cut this", plain marker.
- One click hands the whole take to **Final Cut Pro or DaVinci Resolve** as a timeline (FCPXML), camera already placed as a bubble, markers already on the clip.

## Moments worth talking about
- **GitHub said no.** Claude couldn't create the repo itself, so Jeremy made it by hand (and had to give the Claude GitHub app access to it). A small reminder of where the human still holds the keys.
- **Claude never touched a Mac.** All the code was written in a Linux cloud machine that can't run Mac apps. It was compiled on GitHub's Mac build server, and it **compiled on the first try**.
- **Checking its own homework.** Claude found Apple's official FCPXML rulebook (the DTD) and made the build server validate every timeline file against it, automatically, on every build.
- **The sneaky problem: clocks.** A microphone has its own clock that runs a hair fast or slow compared to the Mac's. Over an hour that can push your voice ~0.1 s out of sync with your screen. Take One quietly corrects it as it records.
- **Constant frame rate.** Most screen recorders only save a frame when something changes, which some editors (especially Resolve) handle badly. Take One writes a steady 60 frames a second.
- **The name.** "Take One": every recording is a take, and the goal is to nail it in one.

## Honest status (first build)
- Compiles cleanly for Apple Silicon and Intel; the timeline export is validated against Apple's spec.
- Recording itself hadn't been tested on a real Mac until Jeremy's first run. First-run bugs are likely and are part of the story.

## Possible segment prompts
- What did you expect to go wrong, and what actually did on the first recording?
- Is it "your" app if you never wrote a line of it?
- What does it feel like to use a tool you asked into existence?
