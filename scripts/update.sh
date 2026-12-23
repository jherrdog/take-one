#!/bin/bash
# Take One's updater. Take One runs this itself; you never need to.
# (It is also the one-time installer: see "Install" in the README.)
#
#   update.sh install                 download the latest build, sign it with this Mac's own
#                                     Take One key, put it in /Applications and open it
#   update.sh stage [--zip FILE]      download (or take FILE), sign, and park it, ready to swap in
#   update.sh swap --app PATH [--wait PID] [--open|--open-bg]
#                                     wait for Take One (PID) to quit, swap the parked build in
#                                     at PATH, then open it again (in front, or behind)
#
# Why sign on this Mac: macOS remembers "Take One may record the screen" by who signed the app.
# A key made once on this Mac (kept in its own keychain in Application Support, never uploaded)
# signs every update the same way, so permissions are kept and nothing has to be allowed again.
set -euo pipefail

REPO="jherrdog/take-one"
BASE="https://github.com/$REPO/releases/download/latest"
BUNDLE_ID="com.pastorwhobuildsapps.takeone"
SUPPORT="${TAKEONE_SUPPORT:-$HOME/Library/Application Support/Take One}"
KC="$SUPPORT/signing.keychain-db"
KCPW_FILE="$SUPPORT/signing.pw"
CN="Take One on this Mac"
PARK="${TAKEONE_PARK:-$HOME/Library/Caches/Take One/update}"
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

log() { printf '%s\n' "$*" >&2; }

# The signing key: made once, then reused for every update.
identity() {
  mkdir -p "$SUPPORT"; chmod 700 "$SUPPORT" 2>/dev/null || true
  if [[ ! -f "$KC" || ! -s "$KCPW_FILE" ]]; then
    log "Making this Mac's Take One signing key (once)…"
    rm -f "$KC"
    local t; t="$(mktemp -d)"
    (umask 077; openssl rand -hex 24 > "$KCPW_FILE")
    cat > "$t/c.cnf" <<EOF
[req]
distinguished_name=dn
prompt=no
x509_extensions=v3
[dn]
CN=$CN
[v3]
basicConstraints=critical,CA:false
keyUsage=critical,digitalSignature
extendedKeyUsage=critical,codeSigning
EOF
    openssl req -new -x509 -newkey rsa:2048 -nodes -days 36500 -config "$t/c.cnf" \
      -keyout "$t/k.pem" -out "$t/c.pem" 2>/dev/null
    local p12pw; p12pw="$(openssl rand -hex 12)"
    openssl pkcs12 -export -inkey "$t/k.pem" -in "$t/c.pem" -out "$t/i.p12" -passout "pass:$p12pw" -name "$CN" 2>/dev/null
    local pw; pw="$(cat "$KCPW_FILE")"
    security create-keychain -p "$pw" "$KC" >/dev/null
    security set-keychain-settings "$KC"            # never locks itself
    security unlock-keychain -p "$pw" "$KC"
    security import "$t/i.p12" -k "$KC" -P "$p12pw" -T /usr/bin/codesign >/dev/null
    security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$pw" "$KC" >/dev/null
    rm -rf "$t"
  fi
  security unlock-keychain -p "$(cat "$KCPW_FILE")" "$KC"
  # The certificate's SHA-1 names the identity without needing it in the login keychain.
  security find-certificate -c "$CN" -Z "$KC" | awk '/SHA-1 hash:/{print $3; exit}'
}

sign() {  # sign APP with this Mac's key
  local app="$1" id; id="$(identity)"
  [[ -n "$id" ]] || { log "No signing key"; return 1; }
  if ! codesign --force --sign "$id" --keychain "$KC" "$app" 2>/dev/null; then
    # Some macOS versions only look in keychains on the search list.
    local list; list="$(security list-keychains -d user | tr -d '"' | xargs)"
    case " $list " in *" $KC "*) ;; *) security list-keychains -d user -s $list "$KC" ;; esac
    codesign --force --sign "$id" --keychain "$KC" "$app"
  fi
  codesign --verify --strict "$app"
}

# Leftovers from earlier updates: an old copy kept aside during a swap that didn't finish, and the copies of
# this script Take One runs from the temporary folder. Nothing of the current app or its settings is touched.
tidy() {
  local app="${1:-/Applications/Take One.app}" tmp="${TMPDIR:-/tmp}"
  local d; for d in "$app".old-*; do [[ -d "$d" && -d "$app" ]] && rm -rf "$d"; done
  find "$tmp" -maxdepth 1 -name 'take-one-update-*.sh' -mtime +1 -delete 2>/dev/null || true
}

stage() {
  local zip="" t
  [[ "${1:-}" == "--zip" ]] && zip="$2"
  t="$(mktemp -d)"; STAGE_TMP="$t"
  trap 'rm -rf "${STAGE_TMP:-}"' EXIT          # a failed download never leaves a half copy behind
  if [[ -z "$zip" ]]; then
    log "Downloading the latest Take One…"
    curl -fsSL --retry 3 -o "$t/TakeOne.zip" "$BASE/TakeOne.zip"
    zip="$t/TakeOne.zip"
  fi
  ditto -x -k "$zip" "$t/x"
  local app="$t/x/Take One.app"
  [[ -d "$app" ]] || { log "The download has no Take One.app"; exit 2; }
  local bid; bid="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist")"
  [[ "$bid" == "$BUNDLE_ID" ]] || { log "Unexpected app ($bid)"; exit 2; }
  codesign --verify --strict "$app"            # arrived whole, exactly as built
  xattr -cr "$app" 2>/dev/null || true
  sign "$app"
  rm -rf "$PARK"; mkdir -p "$PARK"
  mv "$app" "$PARK/Take One.app"
  rm -rf "$t"
  /usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$PARK/Take One.app/Contents/Info.plist"
}

swap() {
  local app="" pid="" open=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --app) app="$2"; shift 2 ;;
      --wait) pid="$2"; shift 2 ;;
      --open) open="front"; shift ;;
      --open-bg) open="back"; shift ;;
      *) shift ;;
    esac
  done
  [[ -n "$app" && -d "$PARK/Take One.app" ]] || exit 0
  if [[ -n "$pid" ]]; then for _ in $(seq 1 600); do kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done; fi
  local old="$app.old-$$"
  if [[ -d "$app" ]]; then mv "$app" "$old"; fi
  if mv "$PARK/Take One.app" "$app"; then
    rm -rf "$old"
    # Tell macOS the app changed, so the Dock and Finder show the new build's icon without a restart.
    touch "$app"
    /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$app" 2>/dev/null || true
  else
    [[ -d "$old" ]] && mv "$old" "$app"      # put the old one back rather than leave nothing
  fi
  case "$open" in
    front) open "$app" ;;
    back) open -g "$app" ;;
  esac
  tidy "$app"
  # Take One runs this from a copy in the temporary folder: remove that copy too.
  case "$(basename "$0")" in take-one-update-*.sh) rm -f "$0" ;; esac
}

cmd="${1:-install}"; shift || true
case "$cmd" in
  stage) stage "$@" ;;
  swap) swap "$@" ;;
  install)
    stage "$@" >/dev/null
    pid="$(pgrep -x TakeOne | head -1 || true)"
    [[ -n "$pid" ]] && osascript -e 'tell application id "com.pastorwhobuildsapps.takeone" to quit' 2>/dev/null || true
    swap --app "/Applications/Take One.app" ${pid:+--wait "$pid"} --open
    log "✓ Take One is installed, and from now on it updates itself."
    ;;
  *) log "usage: update.sh install | stage [--zip FILE] | swap --app PATH [--wait PID] [--open|--open-bg]"; exit 64 ;;
esac
