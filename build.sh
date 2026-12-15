#!/bin/bash
# Builds "Take One.app" into ./build using only Apple's free Command Line Tools
# (full Xcode works too, but isn't required).
#
#   ./build.sh            build for this Mac
#   ./build.sh install    build, then copy to /Applications and open it
#   UNIVERSAL=1 ./build.sh   Apple Silicon + Intel (used by the build server)
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="Take One"
APP="build/${APP_NAME}.app"
MIN_MACOS="14.0"
SDK="$(xcrun --show-sdk-path --sdk macosx)"
SOURCES=()
while IFS= read -r f; do SOURCES+=("$f"); done < <(find Sources -name '*.swift' | sort)

if [[ "${UNIVERSAL:-0}" == "1" ]]; then ARCHS=(arm64 x86_64); else ARCHS=("$(uname -m)"); fi

rm -rf build
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" build/obj

BINS=()
for arch in "${ARCHS[@]}"; do
  echo "▸ Compiling for ${arch}…"
  xcrun swiftc -O -swift-version 5 -parse-as-library \
    -sdk "$SDK" -target "${arch}-apple-macos${MIN_MACOS}" \
    -module-name TakeOne \
    -o "build/obj/TakeOne-${arch}" "${SOURCES[@]}"
  BINS+=("build/obj/TakeOne-${arch}")
done
if [[ ${#BINS[@]} -gt 1 ]]; then
  lipo -create -output "$APP/Contents/MacOS/TakeOne" "${BINS[@]}"
else
  cp "${BINS[0]}" "$APP/Contents/MacOS/TakeOne"
fi

cp Resources/Info.plist "$APP/Contents/Info.plist"
# Build number: the build server passes its run number, so every new build is newer than the last.
# Take One compares it with the latest release's version.json to update itself.
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion ${BUILD_NUMBER:-1}" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :TakeOneCommit string ${GITHUB_SHA:-local}" "$APP/Contents/Info.plist"
cp scripts/update.sh "$APP/Contents/Resources/update.sh"

echo "▸ Adding the clip engine…"
ENGINE="$APP/Contents/Resources/clip-engine"
mkdir -p "$ENGINE"
cp -R clips/clipengine clips/fonts clips/studios clips/make-clips.sh clips/make-publish.sh clips/make-everything.sh clips/watch.sh clips/install-watch.sh clips/requirements.txt "$ENGINE/"
find "$ENGINE" -name '__pycache__' -prune -exec rm -rf {} +

echo "▸ Making the icon…"
ICONSET="build/obj/AppIcon.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s Resources/AppIcon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) Resources/AppIcon.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"

echo "▸ Signing (ad-hoc, for this Mac)…"
codesign --force --sign - "$APP"

echo "✓ Built: $APP"

if [[ "${1:-}" == "install" ]]; then
  rm -rf "/Applications/${APP_NAME}.app"
  cp -R "$APP" /Applications/
  echo "✓ Installed to /Applications/${APP_NAME}.app"
  open "/Applications/${APP_NAME}.app"
fi
