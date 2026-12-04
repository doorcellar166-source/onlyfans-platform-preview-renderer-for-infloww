#!/bin/bash
# Publish a new Wrap Renderer release on GitHub.
#   Usage (Git Bash, from this folder):  ./release.sh 1.3.0 "What changed, one line per item"
# Builds WrapRenderer-Windows.zip and WrapRenderer-Mac.zip from the committed code (main must be
# pushed and clean) and makes them the latest release. The README download links always point to
# the latest release, so coworkers' links never change.
# The Mac zip is built with core.autocrlf=false so the .command launcher keeps LF line endings
# and its executable bit; without that it will not run on a Mac.
set -euo pipefail
VER="${1:?Usage: ./release.sh 1.3.0 \"release notes\"}"
NOTES="${2:-}"
cd "$(dirname "$0")"

[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "Commit your changes first."; exit 1; }
git fetch -q origin
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || { echo "Push main first (git push)."; exit 1; }

OUT="$(mktemp -d)"
git -c core.autocrlf=false archive --format=zip -o "$OUT/WrapRenderer-Mac.zip" HEAD "WrapRenderer MAC"
git archive --format=zip -o "$OUT/WrapRenderer-Windows.zip" HEAD "WrapRenderer PC"

REPO="$(gh repo view --json url -q .url)"
BODY="**Download:** [Windows]($REPO/releases/latest/download/WrapRenderer-Windows.zip) · [Mac]($REPO/releases/latest/download/WrapRenderer-Mac.zip). Unzip, open the folder and double-click the **Start Wrap Renderer** file for your computer.

$NOTES"
gh release create "v$VER" "$OUT/WrapRenderer-Windows.zip" "$OUT/WrapRenderer-Mac.zip" \
  --target main --latest --title "Wrap Renderer v$VER" --notes "$BODY"
echo "Published v$VER"
