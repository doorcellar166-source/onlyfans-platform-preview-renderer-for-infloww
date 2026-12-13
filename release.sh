#!/bin/bash
# Publish a new Wrap Renderer release on GitHub.
#   Usage (Git Bash, from this folder):  ./release.sh 1.3.0 "What changed, one line per item"
#   Test build only (no checks, nothing published):  ./release.sh --dry-run 1.3.0
# Builds WrapRenderer-Windows.zip and WrapRenderer-Mac.zip from the committed WrapRenderer/ folder
# (main must be pushed and clean) and makes them the latest release. Both zips come from the same
# source: the Windows zip leaves out the Mac-only files and the Mac zip leaves out the Windows-only
# files (lists below), so the two builds can never drift apart. The README download links always point to
# the latest release, so download links never change.
# Zips are built with core.autocrlf=false so .gitattributes alone decides line endings: the Mac
# .command keeps LF and its executable bit (or it will not run), the .bat gets CRLF.
# Each zip gets a version.json (not committed): installed copies read it to auto-update from the
# latest release (updater.py). A git checkout has none, so a developer copy never updates itself.
set -euo pipefail
DRY=0; [ "${1:-}" = "--dry-run" ] && { DRY=1; shift; }
VER="${1:?Usage: ./release.sh 1.3.0 \"release notes\"}"
NOTES="${2:-}"
cd "$(dirname "$0")"
[[ "$VER" =~ ^[0-9]+(\.[0-9]+)*$ ]] || { echo "Version must look like 1.3.0 (no leading v)."; exit 1; }
git archive --add-virtual-file=probe:x HEAD -- .gitattributes >/dev/null 2>&1 || { echo "Update Git (2.40+ needed for --add-virtual-file)."; exit 1; }

WIN_ONLY=(overlay_win.py "Start Wrap Renderer.bat")
MAC_ONLY=(overlay_mac.py "Start Wrap Renderer (Mac).command")
excl() { for f in "$@"; do printf ':(exclude)WrapRenderer/%s\0' "$f"; done; }
vjson() { printf '{"version": "%s", "repo": "%s", "asset": "%s"}' "$VER" "$SLUG" "$1"; }
build() {   # build <zip name> <files to leave out...>
  local zip="$1"; shift
  local pathspecs=(); while IFS= read -r -d '' p; do pathspecs+=("$p"); done < <(excl "$@")
  git -c core.autocrlf=false archive --format=zip -o "$OUT/$zip" \
    --add-virtual-file="WrapRenderer/version.json:$(vjson "$zip")" HEAD -- WrapRenderer "${pathspecs[@]}"
}
OUT="$(mktemp -d)"

if [ "$DRY" = 1 ]; then
  SLUG="owner/repo"
  build WrapRenderer-Windows.zip "${MAC_ONLY[@]}"; build WrapRenderer-Mac.zip "${WIN_ONLY[@]}"
  echo "Built (not published): $OUT"; exit 0
fi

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
build WrapRenderer-Windows.zip "${MAC_ONLY[@]}"
build WrapRenderer-Mac.zip "${WIN_ONLY[@]}"

BODY="**Download:** [Windows]($REPO/releases/latest/download/WrapRenderer-Windows.zip) · [Mac]($REPO/releases/latest/download/WrapRenderer-Mac.zip). Unzip, open the folder and double-click the **Start Wrap Renderer** file for your computer.

$NOTES"
gh release create "v$VER" "$OUT/WrapRenderer-Windows.zip" "$OUT/WrapRenderer-Mac.zip" \
  --target main --latest --title "Wrap Renderer v$VER" --notes "$BODY"
echo "Published v$VER"
