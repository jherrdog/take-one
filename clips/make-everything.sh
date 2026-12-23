#!/bin/bash
# Make everything for one episode on this Mac: shorts, cold open, full episode, thumbnail, publish kit.
# Never posts anything. Run it again any time; it carries on from where it stopped.
#
#   make-everything.sh "<Episode folder>"
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV="$HOME/Library/Application Support/Take One/clip-engine-env"
export PATH="/opt/homebrew/opt/ffmpeg-full/bin:/usr/local/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export PYTHONPYCACHEPREFIX="$HOME/Library/Caches/Take One/pycache"   # Python never writes inside the signed app
if [[ $# -lt 1 ]]; then
  echo "Drag the episode's folder onto this window and press Return:"
  read -r INPUT; INPUT="${INPUT%\'}"; INPUT="${INPUT#\'}"; INPUT="${INPUT//\\ / }"
  set -- "$INPUT"
fi
CLIPS_SETUP_ONLY=1 /bin/bash "$HERE/make-clips.sh" "$1"     # installs what's missing, once
cd "$HERE"
set +e
"$ENV/bin/python" -m clipengine.run "$@"
status=$?
set -e
case $status in
  0) printf "\n\033[1;32m✓ Ready to approve.\033[0m Open the approval screen > this episode > Approve & post.\n" ;;
  3) printf "\n\033[1mWaiting\033[0m (see above). It carries on by itself once that's there.\n" ;;
  *) printf "\n\033[1;31mSomething went wrong (above, and in run.log).\033[0m Tell Claude in the project.\n"
     read -r -p "Press Return to close." ;;
esac
exit $status
