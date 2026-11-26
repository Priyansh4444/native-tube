#!/usr/bin/env bash
# Live YouTube scroll benchmark in Chromium, matched to the native wheel suite.
# Same nt-iso image, private 60 Hz Sway output, Intel render node and virtual pointer as
# `run.sh fair`; never touches the owner's browser, cursor or seat. Signed out, muted, one
# search-results page load per pass. Usage: tools/iso-test/web-wheel.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(</sys/class/drm/renderD128/device/vendor) == 0x8086 ]]
out="$PWD/.cache/iso-test/out"
mkdir -p "$out"
run=$(mktemp -d "$out/web-wheel-XXXXXXXX")
for pass in trace cpu; do
    mkdir "$run/$pass"
    nice -n 19 ionice -c3 podman run --rm --network pasta:--no-map-gw --userns=keep-id \
        --security-opt no-new-privileges --cap-drop=ALL --cpus 4 --memory 6g --pids-limit 512 \
        --read-only --tmpfs /tmp:rw,nodev,nosuid,size=1g --device /dev/dri/renderD128 \
        --env NT_WEB_TRACE=$([[ $pass == trace ]] && echo 1 || echo 0) \
        --volume "$PWD/tools/iso-test/web-wheel:/bench:ro" --volume "$run/$pass:/out:rw" \
        --entrypoint /bin/bash localhost/nt-iso:latest /bench/run.sh
done
python3 -I tools/iso-test/web-wheel/analyze.py "$run" | tee "$run/summary.txt"
