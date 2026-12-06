# Runbook for Claude: "cut my clips"

**Where results go (one folder, always):** everything made for the show lands on his Mac in
`~/Movies/Pastor Who Builds Apps/`. Takes are in `Recordings/` (clips in each take's `Clips/`).
Anything made outside a take goes in `~/Movies/Pastor Who Builds Apps/<Episode name>/` with
`Raw/` (source video), `Clips/` (vertical clips, cold open, POST THESE.md, timeline) and
`Episode/` (full episode, thumbnail, srt, UPLOAD KIT.md, FCPXML). Brand pictures go in `Brand/`,
scratch work in `Leftovers - safe to delete/`. Show HQ's Files view lists this folder.

When Jeremy says "cut my clips" (or similar) in the project:

## A. The recording is on his Mac (usual case)
1. Find the take: connected folder `~/Movies/Pastor Who Builds Apps/Recordings/` (`~/Movies/Take One` links there; newest folder with `take.json`), or the folder he names.
2. If `Clips/transcript.txt` is missing, ask him to press **Make clips** in Take One once (it transcribes and renders a first pass with the built-in picker), or run it through Remote Control: `"/Applications/Take One.app/Contents/Resources/clip-engine/make-clips.sh" "<take folder>"`.
3. Read `Clips/transcript.txt` (one sentence per line: `S0012 [mm:ss-mm:ss] text`). Pick 3 to 5 clips and 5 hook soundbites yourself, following the rules in `clipengine/moments.py` (PROMPT). Use his ✅ Good bit markers (`markers.csv`).
4. Write `Clips/moments.json`:
   ```json
   {"picked_by": "claude-thread",
    "clips": [{"start_sentence": 12, "end_sentence": 19, "title": "...", "caption": "...", "hashtags": ["#..."], "why": "..."}],
    "soundbites": [{"start_sentence": 40, "end_sentence": 40, "why": "..."}]}
   ```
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
