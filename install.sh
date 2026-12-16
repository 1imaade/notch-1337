#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/1imaade/notch-1337.git"
SRC_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/notch-1337-src"

for cmd in git python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: $cmd is required to install notch | 1337." >&2
    exit 1
  fi
done

if [ -d "$SRC_DIR/.git" ]; then
  echo "Updating notch | 1337 in $SRC_DIR..."
  git -C "$SRC_DIR" fetch --depth=1 origin main
  git -C "$SRC_DIR" reset --hard origin/main
else
  rm -rf "$SRC_DIR"
  mkdir -p "$(dirname "$SRC_DIR")"
  echo "Cloning notch | 1337 from $REPO_URL..."
  git clone --depth=1 "$REPO_URL" "$SRC_DIR"
fi

cd "$SRC_DIR"
python3 scripts/build_pyz.py
python3 -m attedno --install

echo ""
echo "notch | 1337 is installed and running in your session."
echo "Press Alt + Space (or click the top-bar Notch pill) to open it."
