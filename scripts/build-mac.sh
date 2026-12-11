#!/bin/bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
    echo "Build DocShield from a native Apple Silicon macOS shell." >&2
    exit 1
fi

export UV_PROJECT_ENVIRONMENT="$root/.venv"
uv sync --project backend --locked --group mac
python="$root/.venv/bin/python"
if [[ "$("$python" -c 'import platform; print(platform.machine())')" != arm64 ]]; then
    echo "The locked Python environment must use ARM64." >&2
    exit 1
fi

mkdir -p "$root/build" "$root/dist"
"$python" -m PyInstaller --noconfirm --onedir --windowed \
    --name DocShield --osx-bundle-identifier com.ztuanziyh.docshield \
    --target-architecture arm64 --paths "$root/backend" \
    --workpath "$root/build" --specpath "$root/build" --distpath "$root/dist" \
    --collect-data rapidocr --copy-metadata rapidocr --copy-metadata onnxruntime \
    --collect-binaries onnxruntime \
    --add-data "$root/NOTICE:." \
    "$root/backend/run_desktop.py"

app="$root/dist/DocShield.app"
codesign --verify --deep --strict "$app"
temporary="$(mktemp -d "$root/dist/.zip.XXXXXXXX")"
trap 'rm -rf "$temporary"' EXIT
ditto -c -k --sequesterRsrc --keepParent "$app" "$temporary/DocShield-macOS-arm64.zip"
mv -f "$temporary/DocShield-macOS-arm64.zip" "$root/dist/"
shasum -a 256 "$root/dist/DocShield-macOS-arm64.zip"
rm -rf "$root/dist/DocShield"
