#!/usr/bin/env bash
set -euo pipefail
export XDG_RUNTIME_DIR=$(mktemp -d)
export XDG_SESSION_TYPE=wayland WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1
export WLR_RENDERER=gles2 WLR_RENDER_DRM_DEVICE=/dev/dri/renderD128
export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/intel_icd.json
export NT_INPUT_BACKEND=sway NT_PROBE=1 NT_MUTE=1 NT_NO_MPRIS=1 NT_TRACE=1
export HOME="$XDG_RUNTIME_DIR/home" XDG_CONFIG_HOME="$XDG_RUNTIME_DIR/config"
export XDG_DATA_HOME="$XDG_RUNTIME_DIR/data" XDG_CACHE_HOME="$XDG_RUNTIME_DIR/cache"
mkdir -p "$HOME"
unset DISPLAY WAYLAND_SOCKET WAYLAND_DISPLAY SWAYSOCK HYPRLAND_INSTANCE_SIGNATURE DBUS_SESSION_BUS_ADDRESS
sway -c /iso/sway.conf >/out/sway.log 2>&1 &
sway_pid=$!
pointer=
trap 'if [[ "$pointer" ]]; then kill "$pointer" 2>/dev/null || true; fi; kill "$sway_pid" 2>/dev/null || true' EXIT
shopt -s nullglob
for ((i=0;i<100;i++)); do
    sw=("$XDG_RUNTIME_DIR"/sway-ipc.*.sock)
    wl=("$XDG_RUNTIME_DIR"/wayland-*)
    if [[ -S ${sw[0]:-} && -S ${wl[0]:-} ]]; then break; fi
    kill -0 "$sway_pid"
    sleep .05
done
export SWAYSOCK=${sw[0]} WAYLAND_DISPLAY=${wl[0]##*/}
nt-input __anchor >/out/pointer.log 2>&1 &
pointer=$!
for ((i=0;i<100;i++)); do
    if [[ -s /out/pointer.log ]]; then break; fi
    kill -0 "$pointer"
    sleep .05
done
grep -qx 'private pointer ready' /out/pointer.log
swaymsg -t get_outputs >/out/outputs.json
chromium --version >/out/chromium-version.txt
apps=(iced gpui rune chromium)
for ((r=$1;r<=$2;r++)); do
    for ((j=0;j<4;j++)); do
        app=${apps[$(((r+j-1)%4))]}
        if [[ ${3:-} && " $3 " != *" $app "* ]]; then continue; fi
        run="/out/$(printf '%02d' "$r")-$app"
        mkdir -p "$run"
        now=$(date +%s%N)
        printf '%s\n' "$now" > "$run/recording-request-ns"
        # Wall and monotonic clocks at the same instant, so receipts (wall clock) and the
        # click timers (monotonic) can both be placed on the recording's timeline.
        python -c 'import time; print(time.time_ns(), time.monotonic_ns())' > "$run/clock-pair"
        /capture-recorder -o HEADLESS-1 -D -r 60 -c libx264 -p preset=ultrafast -p threads=1 -x yuv420p -y \
            -f "$run/screen.mkv" >"$run/recording.log" 2>&1 &
        recorder=$!
        sleep .5
        kill -0 "$recorder"
        if [[ $app == chromium ]]; then
            timeout 68 node /bench/browser.mjs "$run" > "$run/driver.log" 2>&1 || true
        else
            timeout 65 python /bench/native.py "$app" "$run" full > "$run/driver.log" 2>&1 || true
        fi

        kill -INT "$recorder" 2>/dev/null || true
        wait "$recorder" || true
        tail -n 2 "$run/driver.log"
        if [[ ! -f "$run/receipt.json" ]]; then printf 'Missing receipt %s\n' "$run"; fi
    done
done
