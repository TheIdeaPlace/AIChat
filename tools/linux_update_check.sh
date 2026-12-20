#!/bin/bash
# Checks that a published Linux AppImage updates itself to the latest release
# (#420): it starts OLD_VERSION's AppImage from ~/Applications on a virtual
# screen, uses Help, Check for Updates, answers Yes, and then checks that the
# AppImage in ~/Applications was replaced in place by the newer version and
# that the new version started.
#
#   tools/linux_update_check.sh OLD_VERSION            # e.g. 0.6.4
#
# Needs the same packages as the Orca check (Xvfb, dbus-run-session, a GTK 3
# desktop's libraries), plus xdotool, curl, python3 and FUSE 2. It runs inside
# tools/linux_a11y_session.sh, so it never touches your own desktop. HOME is a
# folder of its own, so your settings and ~/Applications are left alone.
# Exit status 0 only if the update was applied and the new version started.
set -uo pipefail

if [ $# -lt 1 ]; then
    echo "usage: $0 OLD_VERSION" >&2
    exit 2
fi
OLD="${1#v}"

if [ -z "${TCP_UPDATE_CHECK_INNER:-}" ]; then
    export TCP_UPDATE_CHECK_INNER=1
    exec "$(dirname "$0")/linux_a11y_session.sh" "$(realpath "$0")" "$OLD"
fi

for tool in xdotool curl sha256sum python3; do
    command -v "$tool" >/dev/null 2>&1 || { echo "needs $tool" >&2; exit 2; }
done
case "$(uname -m)" in
    x86_64) ARCH=x64 ;;
    aarch64 | arm64) ARCH=arm64 ;;
    *) echo "no AppImage for $(uname -m)" >&2; exit 2 ;;
esac

WORK="$(mktemp -d)"
# Removed however the check ends, a failure included.
trap 'rm -rf "$WORK"' EXIT
export HOME="$WORK/home"
mkdir -p "$HOME/Applications"
APPIMAGE="$HOME/Applications/TheChatPlace.AppImage"
LOG="$WORK/app.log"
URL="https://github.com/TheIdeaPlace/AIChat/releases/download/v$OLD/TheChatPlace-linux-$ARCH.AppImage"

fail() { echo "FAIL: $*"; echo "--- app output:"; tail -30 "$LOG" 2>/dev/null; exit 1; }

# The version an AppImage reports: its smoke test asks Velopack, which is what
# an update changes.
updater_version() {
    local out="$WORK/smoke.json"
    rm -f "$out"
    APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGE" --smoke-test "$out" >/dev/null 2>&1
    sed -n 's/.*"updater": *"\([^"]*\)".*/\1/p' "$out" 2>/dev/null
}

# The version the update should reach: the newest published release with
# this architecture's AppImage, pre-releases included, as the updater passes
# over a release without its platform's feed.
LATEST="$(curl -fsSL "https://api.github.com/repos/TheIdeaPlace/AIChat/releases?per_page=30" |
    python3 -c '
import json, sys
name = "TheChatPlace-linux-" + sys.argv[1] + ".AppImage"
for release in json.load(sys.stdin):
    if not release.get("draft") and any(a.get("name") == name for a in release.get("assets", [])):
        print(release["tag_name"].lstrip("v"))
        break
' "$ARCH")"
[ -n "$LATEST" ] || fail "couldn't find the latest release with a linux-$ARCH AppImage"
[ "$LATEST" != "$OLD" ] || fail "$OLD is already the latest release; give an older version"
echo "latest release: $LATEST"

echo "downloading $URL"
curl -fsSL -o "$APPIMAGE" "$URL" || fail "couldn't download version $OLD"
chmod +x "$APPIMAGE"
before_sum="$(sha256sum "$APPIMAGE" | cut -d' ' -f1)"
before="$(updater_version)"
[ "$before" = "$OLD" ] || fail "the downloaded AppImage reports '$before', not $OLD"
echo "installed: $before"

"$APPIMAGE" >"$LOG" 2>&1 &
first=$!
window=""
for _ in $(seq 1 60); do
    window="$(xdotool search --name '^The Chat Place' 2>/dev/null | head -1)"
    [ -n "$window" ] && break
    sleep 1
done
[ -n "$window" ] || fail "the window didn't open in 60 seconds"
# The quiet check at start runs first; let it finish so Help's item is ready.
sleep 8

xdotool windowactivate --sync "$window" >/dev/null 2>&1
xdotool windowfocus --sync "$window" >/dev/null 2>&1
xdotool key --clearmodifiers alt+h
sleep 1.5
xdotool key u

question=""
for _ in $(seq 1 60); do
    question="$(xdotool search --name '^Update The Chat Place$' 2>/dev/null | head -1)"
    [ -n "$question" ] && break
    sleep 1
done
[ -n "$question" ] || fail "Check for Updates didn't offer an update in 60 seconds"
echo "update offered"
xdotool windowfocus --sync "$question" >/dev/null 2>&1
xdotool key --clearmodifiers alt+y

# Download, then apply: the first process exits and Velopack replaces the
# AppImage and starts it again.
for _ in $(seq 1 300); do
    kill -0 "$first" 2>/dev/null || break
    sleep 1
done
kill -0 "$first" 2>/dev/null && fail "the app didn't close to install the update in 5 minutes"

after_sum=""
for _ in $(seq 1 60); do
    after_sum="$(sha256sum "$APPIMAGE" | cut -d' ' -f1)"
    [ "$after_sum" != "$before_sum" ] && break
    sleep 1
done
[ "$after_sum" != "$before_sum" ] || fail "the AppImage in ~/Applications wasn't replaced"

restarted=""
for _ in $(seq 1 60); do
    restarted="$(xdotool search --name '^The Chat Place' 2>/dev/null | head -1)"
    [ -n "$restarted" ] && break
    sleep 1
done
pkill -f "$APPIMAGE" >/dev/null 2>&1
pkill -f '/tmp/.mount_TheCha' >/dev/null 2>&1
[ -n "$restarted" ] || fail "the new version didn't start after the update"

after="$(updater_version)"
[ "$after" = "$LATEST" ] || fail "the replaced AppImage reports '$after', not the latest release, $LATEST"
echo "PASS: $OLD updated itself to $after, the latest release, in place, and the new version started"
