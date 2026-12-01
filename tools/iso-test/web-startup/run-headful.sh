#!/usr/bin/env bash
# Inside nt-iso, drawing on the host's live Hyprland display (socket mounted at /run/nt-wayland).
set -euo pipefail
export XDG_RUNTIME_DIR=$(mktemp -d) XDG_SESSION_TYPE=wayland HOME=/tmp/home WAYLAND_DISPLAY=/run/nt-wayland
mkdir -p "$HOME"
chromium --version > /out/version.txt
python /bench/launch.py "${ROUNDS:-6}" "${URL:-https://www.youtube.com/}"
