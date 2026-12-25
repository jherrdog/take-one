#!/bin/bash
# Get a finished episode ready to post, on this Mac. Never posts anything.
#
#   make-publish.sh "<Episode folder>"      (the folder with Raw, Clips, Episode)
#
# Writes <Episode folder>/Publish/: publish.json (the PBA app's Approve screen reads it),
# APPROVE AND POST.md, and audio/<title>.mp3 (the podcast-app master).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV="$HOME/Library/Application Support/Take One/clip-engine-env"
export PATH="/opt/homebrew/opt/ffmpeg-full/bin:/usr/local/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export PYTHONPYCACHEPREFIX="$HOME/Library/Caches/Take One/pycache"   # Python never writes inside the signed app
if [[ ! -x "$ENV/bin/python" ]] || ! command -v ffmpeg >/dev/null; then
  echo "The clip engine isn't set up on this Mac yet: press Make clips once in Take One first." >&2
  exit 4
fi
cd "$HERE"
exec "$ENV/bin/python" -m clipengine.publish "$@"
