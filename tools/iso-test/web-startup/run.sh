#!/usr/bin/env bash
# Inside nt-iso: start Chromium with a startup trace, ROUNDS times, on the private headless Sway.
set -euo pipefail
export XDG_RUNTIME_DIR=$(mktemp -d) XDG_SESSION_TYPE=wayland HOME=/tmp/home
mkdir -p "$HOME"
unset DISPLAY WAYLAND_SOCKET WAYLAND_DISPLAY SWAYSOCK HYPRLAND_INSTANCE_SIGNATURE DBUS_SESSION_BUS_ADDRESS
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=gles2 WLR_RENDER_DRM_DEVICE=/dev/dri/renderD128
sway -c /iso/sway.conf >/out/sway.log 2>&1 &
sway_pid=$!
trap 'kill $sway_pid 2>/dev/null || true' EXIT
shopt -s nullglob
for ((i=0;i<100;i++)); do
  sock=("$XDG_RUNTIME_DIR"/sway-ipc.*.sock); dis=("$XDG_RUNTIME_DIR"/wayland-*)
  [[ -S ${sock[0]:-} && -S ${dis[0]:-} ]] && break; sleep .05
done
export SWAYSOCK=${sock[0]} WAYLAND_DISPLAY=${dis[0]##*/}
chromium --version > /out/version.txt
python /bench/launch.py "${ROUNDS:-6}" "${URL:-https://www.youtube.com/}"
