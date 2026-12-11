#!/bin/sh
# Install Project Radar (native Rust Rune app) for the current user only.
# No sudo, no system paths, no external deployment. Builds the release
# binary from the radar-app directory next to this script.
set -eu
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
APP_DIR="$REPO/clients/radar-app"
PACKAGING_DIR="$APP_DIR/packaging"
BIN_SRC="$APP_DIR/target/release/project-radar"
BIN_DST="$HOME/.local/bin/project-radar"
DESKTOP_DST="$HOME/.local/share/applications/project-radar.desktop"
ICON_DST="$HOME/.local/share/icons/hicolor/scalable/apps/project-radar.svg"
if ! command -v cargo >/dev/null 2>&1; then
  echo 'cargo not found in PATH; install Rust first, then rerun this script.' >&2
  exit 1
fi
cargo build --release --manifest-path "$APP_DIR/Cargo.toml"
if [ ! -x "$BIN_SRC" ]; then
  echo "release binary not found after build: $BIN_SRC" >&2
  exit 1
fi
install -Dm755 "$BIN_SRC" "$BIN_DST"
install -Dm644 "$PACKAGING_DIR/project-radar.desktop" "$DESKTOP_DST"
install -Dm644 "$PACKAGING_DIR/project-radar.svg" "$ICON_DST"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f "$HOME/.local/share/icons/hicolor" || true
echo 'Installed:'
echo "  $BIN_DST"
echo "  $DESKTOP_DST"
echo "  $ICON_DST"
echo 'Launch from the app menu as Project Radar, or run: project-radar'
