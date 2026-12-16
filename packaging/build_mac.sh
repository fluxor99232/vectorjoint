#!/usr/bin/env bash
# Build VectorJoint.app (and a .dmg) on a Mac.
#
#   packaging/build_mac.sh            # for this Mac's architecture
#
# Needs nothing installed beforehand: it uses `uv` (and fetches it from astral.sh if
# missing), which downloads a suitable Python by itself. Set NO_UV=1 to use your own
# Python 3.11-3.13 instead, SKIP_TESTS=1 to skip the self-test.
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
  uv venv --allow-existing --python 3.12 "$VENV"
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
# the designer's app icon (docs/brand), every macOS size, as iconutil names them
iconutil -c icns packaging/AppIcon.iconset -o packaging/VectorJoint.icns

if [ -z "${SKIP_TESTS:-}" ]; then
  echo "==> self-test"
  "$VENV/bin/python" -m pytest -q tests || { echo "tests failed" >&2; exit 1; }
fi

echo "==> app bundle"
rm -rf build/pyinstaller dist/VectorJoint dist/VectorJoint.app
"$VENV/bin/pyinstaller" --noconfirm --clean --workpath build/pyinstaller --distpath dist packaging/VectorJoint.spec

echo "==> smoke test"
QT_QPA_PLATFORM=offscreen dist/VectorJoint.app/Contents/MacOS/VectorJoint cli examples/butt_box.step -o build/smoke/box_cut >/dev/null
tr -d '\n' < "$(ls build/smoke/box_cut_laser_*.svg | head -1)" | grep -q 'id="ENGRAVE"[^>]*> *<path' \
  || { echo "the packaged command line wrote no part names (fonts not found)" >&2; exit 1; }

# Sign a clean copy outside the project: files on an iCloud-synced Desktop (or unpacked
# from a download) carry Finder metadata that codesign refuses ("detritus not allowed").
echo "==> signing"
STAGE="$(mktemp -d)"
ditto --norsrc --noextattr --noacl dist/VectorJoint.app "$STAGE/VectorJoint.app"
xattr -cr "$STAGE/VectorJoint.app"
# ad-hoc signature so Apple Silicon will run it (use your Developer ID to distribute)
codesign --force --deep --sign "${VECTORJOINT_SIGN_ID:--}" "$STAGE/VectorJoint.app"
codesign --verify --deep "$STAGE/VectorJoint.app"

echo "==> disk image"
rm -f dist/VectorJoint.dmg
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname VectorJoint -srcfolder "$STAGE" -ov -format UDZO dist/VectorJoint.dmg >/dev/null
rm -rf dist/VectorJoint.app
ditto "$STAGE/VectorJoint.app" dist/VectorJoint.app
rm -rf "$STAGE"

echo
echo "Done: dist/VectorJoint.app and dist/VectorJoint.dmg"
echo "Install: open dist/VectorJoint.dmg and drag VectorJoint into Applications."
echo "Command line: dist/VectorJoint.app/Contents/MacOS/VectorJoint cli design.step --watch"
