#!/bin/sh
# Remove the user-local Project Radar install. No sudo. Removes only
# the three files install.sh created (binary, desktop entry, icon).
# Touches nothing else: not the repo, the build tree, or any user data.
set -eu
rm -f "$HOME/.local/bin/project-radar"
rm -f "$HOME/.local/share/applications/project-radar.desktop"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/project-radar.svg"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f "$HOME/.local/share/icons/hicolor" || true
echo 'Removed the project-radar binary, desktop entry, and icon only; nothing else was touched.'
