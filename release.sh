#!/bin/bash
# Publish a new Wrap Renderer release on GitHub.
#   Usage (Git Bash, from this folder):  ./release.sh 1.3.0 "What changed, one line per item"
# Builds WrapRenderer-Windows.zip and WrapRenderer-Mac.zip from the committed code (main must be
# pushed and clean) and makes them the latest release. The README download links always point to
# the latest release, so coworkers' links never change.
# The Mac zip is built with core.autocrlf=false so the .command launcher keeps LF line endings
# and its executable bit; without that it will not run on a Mac.
# Each zip gets a version.json (not committed): coworkers' copies read it to auto-update from the
# latest release (updater.py). A git checkout has none, so a developer copy never updates itself.
set -euo pipefail
VER="${1:?Usage: ./release.sh 1.3.0 \"release notes\"}"
NOTES="${2:-}"
cd "$(dirname "$0")"
[[ "$VER" =~ ^[0-9]+(\.[0-9]+)*$ ]] || { echo "Version must look like 1.3.0 (no leading v)."; exit 1; }
git archive -h 2>&1 | grep -q -- --add-virtual-file || { echo "Update Git (2.40+ needed for --add-virtual-file)."; exit 1; }

[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "Commit your changes first."; exit 1; }
git fetch -q origin
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || { echo "Push main first (git push)."; exit 1; }

REPO="$(gh repo view --json url -q .url)"
SLUG="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
if gh release view "v$VER" >/dev/null 2>&1; then echo "v$VER already exists."; exit 1; fi
LATEST="$(gh release view --json tagName -q .tagName 2>/dev/null || true)"
if [ -n "$LATEST" ] && [ "$(printf '%s\n%s\n' "${LATEST#v}" "$VER" | sort -V | tail -1)" != "$VER" ]; then
  echo "v$VER is not newer than the latest release ($LATEST); copies would not update to it."; exit 1
fi
vjson() { printf '{"version": "%s", "repo": "%s", "asset": "%s"}' "$VER" "$SLUG" "$1"; }

OUT="$(mktemp -d)"
git -c core.autocrlf=false archive --format=zip -o "$OUT/WrapRenderer-Mac.zip" \
  --add-virtual-file="WrapRenderer MAC/version.json:$(vjson WrapRenderer-Mac.zip)" HEAD "WrapRenderer MAC"
git archive --format=zip -o "$OUT/WrapRenderer-Windows.zip" \
  --add-virtual-file="WrapRenderer PC/version.json:$(vjson WrapRenderer-Windows.zip)" HEAD "WrapRenderer PC"

BODY="**Download:** [Windows]($REPO/releases/latest/download/WrapRenderer-Windows.zip) · [Mac]($REPO/releases/latest/download/WrapRenderer-Mac.zip). Unzip, open the folder and double-click the **Start Wrap Renderer** file for your computer.

$NOTES"
gh release create "v$VER" "$OUT/WrapRenderer-Windows.zip" "$OUT/WrapRenderer-Mac.zip" \
  --target main --latest --title "Wrap Renderer v$VER" --notes "$BODY"
echo "Published v$VER"
