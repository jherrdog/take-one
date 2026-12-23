#!/bin/bash
# Take One's background helper (macOS runs it; see install-watch.sh). One pass of clipengine.watch.
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV="$HOME/Library/Application Support/Take One/clip-engine-env"
export PATH="/opt/homebrew/opt/ffmpeg-full/bin:/usr/local/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PYTHONPYCACHEPREFIX="$HOME/Library/Caches/Take One/pycache"   # Python never writes inside the signed app
[[ -x "$ENV/bin/python" ]] && command -v ffmpeg >/dev/null || exit 0   # set up on the first Make clips
cd "$HERE" && exec "$ENV/bin/python" -m clipengine.watch --once
