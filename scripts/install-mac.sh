#!/bin/bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
source_app="$(
    cd "$(dirname "${1:-$root/dist/DocShield.app}")"
    printf '%s/%s\n' "$PWD" "$(basename "${1:-$root/dist/DocShield.app}")"
)"
target="/Applications/DocShield.app"
executable="$source_app/Contents/MacOS/DocShield"

if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 || ! -x "$executable" ]]; then
    echo "Supply a built DocShield.app on Apple Silicon macOS." >&2
    exit 1
fi
if [[ "$source_app" == "$target" ]] || pgrep -x DocShield >/dev/null; then
    echo "Quit DocShield and supply a separate app bundle to install." >&2
    exit 1
fi

codesign --verify --deep --strict "$source_app"
stage="$(mktemp -d "/Applications/.docshield-install.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
ditto "$source_app" "$stage/DocShield.app"
codesign --verify --deep --strict "$stage/DocShield.app"
previous=""
if [[ -e "$target" || -L "$target" ]]; then
    previous="$(mktemp -d "/Applications/.docshield-previous.XXXXXXXX")"
    mv "$target" "$previous/DocShield.app"
fi
if ! mv "$stage/DocShield.app" "$target"; then
    if [[ -n "$previous" ]]; then
        mv "$previous/DocShield.app" "$target"
    fi
    exit 1
fi
echo "Installed $target"
if [[ -n "$previous" ]]; then
    echo "Previous application saved at $previous/DocShield.app"
fi
