#!/usr/bin/env bash
# End-to-end test on a real talking-head recording (CC-licensed, from Wikimedia Commons).
# Simulates a second phone: the same footage, mirrored, tighter, started 2.4 s earlier, with its own room noise.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-/tmp/clipengine-real}"
mkdir -p "$OUT/src"
cd "$OUT/src"
TITLE="File:Ward_Cunningham,_Inventor_of_the_Wiki.webm"
URL=$(curl -sSL "https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo&iiprop=url&titles=$TITLE" \
      | python3 -c 'import json,sys; d=json.load(sys.stdin); print(next(iter(d["query"]["pages"].values()))["imageinfo"][0]["url"])')
echo "source: $URL"
[ -f orig.webm ] || curl -sSL -A "clipengine-selftest/1.0" -o orig.webm "$URL"
ffprobe -v error -show_entries stream=codec_type,width,height:format=duration -of compact orig.webm
ffmpeg -y -v error -ss 8 -i orig.webm -t 300 -c:v libx264 -preset veryfast -crf 18 -c:a aac -ar 48000 main.mp4
ffmpeg -y -v error -ss 5.6 -i orig.webm -t 303 \
  -vf "hflip,crop=iw*0.8:ih*0.8:iw*0.12:ih*0.06,scale=1920:1080,eq=saturation=0.85" \
  -af "volume=0.5,highpass=f=150" -c:v libx264 -preset veryfast -crf 20 -c:a aac -ar 48000 side.mp4
cd "$HERE"
python3 -m clipengine "$OUT/src/main.mp4" --angle2 "$OUT/src/side.mp4" --out "$OUT/Clips" \
  --count 3 --picker "${PICKER:-builtin}" --model "${WHISPER:-small.en}" --title "Clip engine test"
cd "$OUT/Clips"
# the quality gate may hold shorts back (this CC test video is a tight close-up interview, not the house frame):
# every short must be either ready here or in the held-back folder, with the READ ME explaining it
test -f "READ ME FIRST.md" || { echo "no quality READ ME"; exit 1; }
shopt -s nullglob
held=("Held back by the quality check"/clip-*.mp4)
ready=(clip-*.mp4)
echo "quality gate: ${#ready[@]} ready, ${#held[@]} held back"
[ $(( ${#ready[@]} + ${#held[@]} )) -ge 1 ] || { echo "no shorts at all"; exit 1; }
for f in "${held[@]}"; do cp "$f" "held-back-$(basename "$f")"; done
for f in clip-*.mp4 held-back-clip-*.mp4; do
  ffmpeg -y -v error -i "$f" -vf "fps=1/6,scale=270:-2,tile=6x1" -frames:v 1 "sheet-${f%.mp4}.png"
done
ffmpeg -y -v error -i hook-cold-open.mp4 -vf "fps=1/3,scale=480:-2,tile=4x3" -frames:v 1 sheet-hook.png
ls -la
