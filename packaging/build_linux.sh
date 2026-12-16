#!/usr/bin/env bash
# Build VectorJoint for Linux: dist/VectorJoint-<arch>.AppImage (one file, runs on most
# distributions from 2021 on) and dist/VectorJoint-linux-<arch>.tar.gz (the same, unpacked).
#
#   packaging/build_linux.sh            # for this machine's architecture (x86_64 or aarch64)
#
# Needs curl and glibc 2.34 or newer (Ubuntu 22.04, Debian 12, Fedora 35; ARM: glibc 2.39); everything else is fetched:
# `uv` (from astral.sh, if missing) brings its own Python, and appimagetool comes from GitHub.
# Set NO_UV=1 to use your own Python 3.11-3.13, SKIP_TESTS=1 to skip the self-test.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
VENV="$ROOT/build/venv"
ARCH="$(uname -m)"
export PATH="$HOME/.local/bin:$PATH"

if [ -z "${NO_UV:-}" ] && ! command -v uv >/dev/null 2>&1; then
  echo "==> installing uv (Python package manager) into ~/.local/bin"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
if [ -z "${NO_UV:-}" ] && command -v uv >/dev/null 2>&1; then
  uv venv --allow-existing --python 3.12 "$VENV"
  PIP="uv pip install --python $VENV/bin/python"
else
  PY="${PYTHON:-python3}"
  "$PY" -m venv "$VENV"
  "$VENV/bin/python" -m pip install -U pip
  PIP="$VENV/bin/python -m pip install"
fi
$PIP -r requirements.txt pyinstaller pytest

if [ -z "${SKIP_TESTS:-}" ]; then
  echo "==> self-test"
  QT_QPA_PLATFORM=offscreen "$VENV/bin/python" -m pytest -q tests || { echo "tests failed" >&2; exit 1; }
fi

echo "==> app"
rm -rf build/pyinstaller dist/VectorJoint
"$VENV/bin/pyinstaller" --noconfirm --clean --workpath build/pyinstaller --distpath dist packaging/VectorJoint.spec

echo "==> smoke test"
QT_QPA_PLATFORM=offscreen dist/VectorJoint/VectorJoint cli examples/butt_box.step -o build/smoke/box_cut >/dev/null
ls build/smoke/box_cut_laser_*.svg >/dev/null
tr -d '\n' < "$(ls build/smoke/box_cut_laser_*.svg | head -1)" | grep -q 'id="ENGRAVE"[^>]*> *<path' \
  || { echo "the packaged command line wrote no part names (fonts not found)" >&2; exit 1; }

echo "==> AppImage"
APPDIR="build/VectorJoint.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/mime/packages" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps" "$APPDIR/usr/share/icons/hicolor/512x512/apps"
cp -a dist/VectorJoint "$APPDIR/usr/lib/VectorJoint"
cp packaging/linux/AppRun "$APPDIR/AppRun"
cp packaging/linux/vectorjoint.desktop "$APPDIR/vectorjoint.desktop"
cp packaging/linux/vectorjoint.desktop "$APPDIR/usr/share/applications/"
cp packaging/linux/vectorjoint-mime.xml "$APPDIR/usr/share/mime/packages/vectorjoint.xml"
cp packaging/AppIcon.iconset/icon_256x256.png "$APPDIR/vectorjoint.png"
cp packaging/AppIcon.iconset/icon_256x256.png "$APPDIR/usr/share/icons/hicolor/256x256/apps/vectorjoint.png"
cp packaging/AppIcon.iconset/icon_512x512.png "$APPDIR/usr/share/icons/hicolor/512x512/apps/vectorjoint.png"
TOOL="build/appimagetool-$ARCH.AppImage"
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$ARCH.AppImage"
  chmod +x "$TOOL"
fi
rm -f "dist/VectorJoint-$ARCH.AppImage"
# --appimage-extract-and-run: works without FUSE (containers, CI)
ARCH="$ARCH" "$TOOL" --appimage-extract-and-run --no-appstream "$APPDIR" "dist/VectorJoint-$ARCH.AppImage"

echo "==> archive"
tar -C "$APPDIR/usr/lib" -czf "dist/VectorJoint-linux-$ARCH.tar.gz" VectorJoint

echo
echo "Done: dist/VectorJoint-$ARCH.AppImage and dist/VectorJoint-linux-$ARCH.tar.gz"
echo "Run: chmod +x dist/VectorJoint-$ARCH.AppImage && dist/VectorJoint-$ARCH.AppImage"
echo "Command line: dist/VectorJoint-$ARCH.AppImage cli design.step --watch"
