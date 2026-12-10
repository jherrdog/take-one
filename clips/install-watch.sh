#!/bin/bash
# Installs (or refreshes) the helper that files dropped phone videos into their episode and makes
# everything for it. Take One runs this every time it opens; it only changes something when needed.
#   install-watch.sh            install / refresh        install-watch.sh remove    take it away
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.pastorbuildsapps.autopickup"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/Take One helper.log"
if [[ "${1:-}" == "remove" ]]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true; rm -f "$PLIST"; echo "removed"; exit 0
fi
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
x() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }
NEW="$(cat <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$(x "$HERE/watch.sh")</string></array>
  <key>WatchPaths</key><array>
    <string>$(x "$HOME/Downloads")</string>
    <string>$(x "$HOME/Movies")</string>
    <string>$(x "$HOME/Movies/Pastor Who Builds Apps")</string>
  </array>
  <key>StartInterval</key><integer>600</integer>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>ProcessType</key><string>Background</string>
  <key>LowPriorityIO</key><false/>
  <key>AssociatedBundleIdentifiers</key><string>com.pastorwhobuildsapps.takeone</string>
  <key>StandardOutPath</key><string>$(x "$LOG")</string>
  <key>StandardErrorPath</key><string>$(x "$LOG")</string>
</dict></plist>
P
)"
if [[ -f "$PLIST" ]] && [[ "$(cat "$PLIST")" == "$NEW" ]] && launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
  exit 0
fi
printf '%s\n' "$NEW" > "$PLIST.tmp" && mv "$PLIST.tmp" "$PLIST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "helper installed"
