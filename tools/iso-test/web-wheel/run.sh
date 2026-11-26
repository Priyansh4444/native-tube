#!/usr/bin/env bash
set -euo pipefail
export XDG_RUNTIME_DIR=$(mktemp -d) NT_INPUT_BACKEND=sway XDG_SESSION_TYPE=wayland
export HOME=$XDG_RUNTIME_DIR/home
mkdir -p "$HOME"
unset DISPLAY WAYLAND_SOCKET WAYLAND_DISPLAY SWAYSOCK HYPRLAND_INSTANCE_SIGNATURE DBUS_SESSION_BUS_ADDRESS
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=gles2 WLR_RENDER_DRM_DEVICE=/dev/dri/renderD128
sway -c /iso/sway.conf >/out/sway.log 2>&1 &
sway_pid=$!
browser=
anchor=
trap 'kill "$sway_pid" ${browser:-} ${anchor:-} 2>/dev/null || true' EXIT
shopt -s nullglob
for ((i=0;i<100;i++)); do
  sock=("$XDG_RUNTIME_DIR"/sway-ipc.*.sock)
  dis=("$XDG_RUNTIME_DIR"/wayland-*)
  if [[ -S ${sock[0]:-} && -S ${dis[0]:-} ]]; then break; fi
  kill -0 "$sway_pid"
  sleep .05
done
export SWAYSOCK=${sock[0]} WAYLAND_DISPLAY=${dis[0]##*/}
swaymsg -t get_outputs >/out/outputs.json
chromium --version >/out/chromium-version.txt
chromium --no-sandbox --no-first-run --no-default-browser-check --disable-sync --disable-background-networking --user-data-dir="$HOME/profile" --class=nttest-chromium --ozone-platform=wayland --window-size=1280,800 --kiosk --mute-audio --remote-debugging-port=9333 about:blank >/out/browser.log 2>&1 &
browser=$!
nt-input __anchor >/out/input.log 2>&1 &
anchor=$!
node /bench/wheel.mjs "$browser"
