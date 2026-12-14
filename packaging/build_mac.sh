#!/usr/bin/env bash
# Build Tabsmith.app (and a .dmg) on a Mac.
#
#   packaging/build_mac.sh            # for this Mac's architecture
#
# Needs nothing installed beforehand: it uses `uv` (and fetches it from astral.sh if
# missing), which downloads a suitable Python by itself. Set NO_UV=1 to use your own
# Python 3.11-3.13 instead.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
VENV="$ROOT/build/venv"
export PATH="$HOME/.local/bin:$PATH"

if [ -z "${NO_UV:-}" ] && ! command -v uv >/dev/null 2>&1; then
  echo "==> installing uv (Python package manager) into ~/.local/bin"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

if [ -z "${NO_UV:-}" ] && command -v uv >/dev/null 2>&1; then
  uv venv --python 3.12 "$VENV"
  PIP="uv pip install --python $VENV/bin/python"
else
  PY="${PYTHON:-}"
  if [ -z "$PY" ]; then
    for c in python3.13 python3.12 python3.11 python3; do
      if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,13)))'; then
        PY="$c"; break
      fi
    done
  fi
  if [ -z "$PY" ]; then
    echo "Need Python 3.11-3.13: brew install python@3.12 (or install uv: brew install uv)" >&2
    exit 1
  fi
  "$PY" -m venv "$VENV"
  "$VENV/bin/python" -m pip install -U pip
  PIP="$VENV/bin/python -m pip install"
fi

$PIP -r requirements.txt pyinstaller pytest

echo "==> icon"
rm -rf packaging/Tabsmith.iconset
"$VENV/bin/python" packaging/make_icon.py packaging/Tabsmith.iconset
iconutil -c icns packaging/Tabsmith.iconset -o packaging/Tabsmith.icns

echo "==> self-test"
"$VENV/bin/python" -m pytest -q tests || { echo "tests failed" >&2; exit 1; }

echo "==> app bundle"
rm -rf build/pyinstaller dist/Tabsmith dist/Tabsmith.app
"$VENV/bin/pyinstaller" --noconfirm --clean --workpath build/pyinstaller --distpath dist packaging/Tabsmith.spec

# Sign a clean copy outside the project: files on an iCloud-synced Desktop (or unpacked
# from a download) carry Finder metadata that codesign refuses ("detritus not allowed").
echo "==> signing"
STAGE="$(mktemp -d)"
ditto --norsrc --noextattr --noacl dist/Tabsmith.app "$STAGE/Tabsmith.app"
xattr -cr "$STAGE/Tabsmith.app"
# ad-hoc signature so Apple Silicon will run it (use your Developer ID to distribute)
codesign --force --deep --sign "${TABSMITH_SIGN_ID:--}" "$STAGE/Tabsmith.app"
codesign --verify --deep "$STAGE/Tabsmith.app"

echo "==> disk image"
rm -f dist/Tabsmith.dmg
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname Tabsmith -srcfolder "$STAGE" -ov -format UDZO dist/Tabsmith.dmg >/dev/null
rm -rf dist/Tabsmith.app
ditto "$STAGE/Tabsmith.app" dist/Tabsmith.app
rm -rf "$STAGE"

echo
echo "Done: dist/Tabsmith.app and dist/Tabsmith.dmg"
echo "Install: open dist/Tabsmith.dmg and drag Tabsmith into Applications."
echo "Command line: dist/Tabsmith.app/Contents/MacOS/Tabsmith cli design.step --watch"
