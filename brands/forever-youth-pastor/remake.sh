#!/bin/bash
# Re-make finished episodes in the Forever Youth Pastor look, reusing their transcript and plans.
#
#   remake.sh "<episode folder>" [...]     e.g. ~/Movies/Pastor\ Who\ Builds\ Apps/Test\ 1\ -\ ...
#
# Each one becomes ~/Movies/Forever Youth Pastor/<episode title>/ (Raw is an APFS clone: no extra space).
# Words that mention Pastor Builds Apps are taken out of the publish plan. Never posts anything.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENGINE="$(cd "$HERE/../../clips" && pwd)"
PY="$HOME/Library/Application Support/Take One/clip-engine-env/bin/python"
export CLIPENGINE_STUDIO="$HERE/studio.json" CLIPENGINE_NO_NOTIFY=1
export PATH="/opt/homebrew/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
OUT="$HOME/Movies/Forever Youth Pastor"
mkdir -p "$OUT"
for SRC in "$@"; do
  SRC="${SRC%/}"
  TITLE="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["episode"])' "$SRC/Publish/publish.json" 2>/dev/null || basename "$SRC")"
  DST="$OUT/${TITLE//\//-}"
  echo "== $TITLE"
  mkdir -p "$DST/Raw" "$DST/Clips" "$DST/Publish"
  if [ -z "$(ls -A "$DST/Raw")" ]; then
    if [ -n "$(ls -A "$SRC/Raw" 2>/dev/null)" ]; then cp -cpR "$SRC/Raw/." "$DST/Raw/"
    else REC="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["recording"])' "$SRC/run-status.json")"; cp -cp "$REC" "$DST/Raw/"; fi
  fi
  for f in transcript.json transcript.txt moments.json coldopen.json episode.json; do
    [ -f "$SRC/Clips/$f" ] && [ ! -f "$DST/Clips/$f" ] && cp "$SRC/Clips/$f" "$DST/Clips/$f"
  done
  [ -f "$DST/Publish/publish-plan.json" ] || "$PY" "$HERE/clean_plan.py" "$SRC/Publish/publish-plan.json" "$DST/Publish/publish-plan.json"
  (cd "$ENGINE" && "$PY" -m clipengine.run "$DST") || echo "!! $TITLE stopped (see $DST/run.log)"
done
