#!/bin/bash
# Make clips from a recording, on this Mac.
#
#   make-clips.sh <take folder | folder of camera files | video> [more clipengine options]
#
# The first run sets things up (a few minutes, once): ffmpeg through Homebrew,
# and a private Python with the speech model. After that it just runs.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SUPPORT="$HOME/Library/Application Support/Take One"
ENV="$SUPPORT/clip-engine-env"
export PATH="/opt/homebrew/opt/ffmpeg-full/bin:/usr/local/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export PYTHONPYCACHEPREFIX="$HOME/Library/Caches/Take One/pycache"   # Python never writes inside the signed app

say_step() { printf "\n\033[1;31m▸\033[0m \033[1m%s\033[0m\n" "$1"; }

if [[ $# -lt 1 ]]; then
  echo "Drag a take folder (or a video) onto this window and press Return:"
  read -r INPUT
  INPUT="${INPUT%\'}"; INPUT="${INPUT#\'}"; INPUT="${INPUT//\\ / }"
  set -- "$INPUT"
fi

printf "\033[1mTake One Studio · clip engine\033[0m\n"

if ! command -v ffmpeg >/dev/null; then
  say_step "Installing ffmpeg (once)"
  if ! command -v brew >/dev/null; then
    echo "Homebrew isn't installed yet. Installing it now; it will ask for your Mac password."
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || /usr/local/bin/brew shellenv)"
  fi
  brew install ffmpeg
fi

if command -v brew >/dev/null && ! ffmpeg -hide_banner -filters 2>/dev/null | grep -E '^ *[A-Z.]+ +ass ' >/dev/null; then
  say_step "Installing the full ffmpeg, for captions and on-screen text (once)"
  brew install ffmpeg-full || echo "  (couldn't install ffmpeg-full: captions won't render)"
  brew upgrade ffmpeg >/dev/null 2>&1 || true   # its shared libraries move on with ffmpeg-full's; keep plain ffmpeg working
fi

if ! command -v tesseract >/dev/null && command -v brew >/dev/null; then
  say_step "Installing tesseract, for reading screen recordings (once)"
  brew install tesseract || echo "  (skipped: screen recordings will be matched by what you say in them)"
fi

if ! command -v fluidsynth >/dev/null && command -v brew >/dev/null; then
  say_step "Installing fluidsynth, for the cold open's music (once)"
  brew install fluid-synth || echo "  (skipped: the music will use a simpler built-in sound)"
fi
SF="$SUPPORT/FluidR3_GM.sf2"
if [[ ! -f "$SF" ]] && command -v fluidsynth >/dev/null; then
  say_step "Getting the music instruments (FluidR3 GM soundfont, MIT licence, once)"
  TMPD="$(mktemp -d)"
  if curl -fsSL -o "$TMPD/sf.deb" "http://archive.ubuntu.com/ubuntu/pool/universe/f/fluid-soundfont/fluid-soundfont-gm_3.1-5.3_all.deb" \
     && (cd "$TMPD" && tar -xf sf.deb && tar -xf data.tar.* ./usr/share/sounds/sf2/FluidR3_GM.sf2) \
     && mkdir -p "$SUPPORT" && mv "$TMPD/usr/share/sounds/sf2/FluidR3_GM.sf2" "$SF"; then
    echo "  ok"
  else
    echo "  (couldn't get it: the music will use a simpler built-in sound)"
  fi
  rm -rf "$TMPD"
fi

if ! command -v uv >/dev/null; then
  say_step "Installing uv, a small Python manager (once)"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

STAMP="$ENV/.requirements"
if [[ ! -x "$ENV/bin/python" ]] || ! cmp -s "$HERE/requirements.txt" "$STAMP"; then
  say_step "Setting up the clip engine (once)"
  mkdir -p "$SUPPORT"
  uv venv --python 3.12 "$ENV" >/dev/null
  VIRTUAL_ENV="$ENV" uv pip install -q -r "$HERE/requirements.txt"
  cp "$HERE/requirements.txt" "$STAMP"
fi

[[ -n "${CLIPS_SETUP_ONLY:-}" ]] && exit 0   # make-everything.sh and the helper only need the setup

INPUT="$1"; shift
if [[ -d "$INPUT" ]]; then OUT="$INPUT/Clips"; else OUT="$(dirname "$INPUT")/Clips"; fi

say_step "Making clips"
cd "$HERE"
set +e
"$ENV/bin/python" -m clipengine "$INPUT" --model "${CLIPENGINE_MODEL:-large-v3-turbo}" "$@"
status=$?
set -e

if [[ $status -eq 0 ]]; then
  if [[ -z "${CLIPS_NO_OPEN:-}" ]]; then   # Take One opens the episode's copy itself
    open "$OUT"
    [[ -f "$OUT/POST THESE.md" ]] && open -e "$OUT/POST THESE.md"
  fi
  printf "\n\033[1;32m✓ Done.\033[0m Your clips are open in Finder. You can close this window.\n"
elif [[ $status -eq 3 ]]; then
  printf "\033[1mWaiting for the phone videos (see above).\033[0m You can close this window.\n"
  exit 3
else
  printf "\n\033[1;31mSomething went wrong (above).\033[0m Copy this window's text into the project and Claude will fix it.\n"
  read -r -p "Press Return to close."
fi
