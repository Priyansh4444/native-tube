#!/usr/bin/env bash
# Record iced, GPUI, Rune and Chromium doing the same live-YouTube walkthrough (scroll, search,
# first play, related video) in the isolated nt-iso container: private 1280x800 Sway output,
# virtual pointer, muted, signed out. Never touches the owner's display or cursor.
#
#   tools/iso-test/four-way/driver.sh FIRST_ROUND LAST_ROUND OUT_DIR BIN_DIR [APPS]
#
# BIN_DIR holds nt-iced, nt-gpui and nt-rune. Each run writes OUT/NN-<app>/screen.mkv plus
# receipt.json and events.jsonl. The helpers screen-timer and search-timer are built from
# screencopy.c, pointer.c and search-timer.c inside the nt-iso image; keep the built binaries
# next to these sources (they are not committed).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
out=$(realpath -m "$3")
bins=$(realpath "$4")
mkdir -p "$out"
podman run --rm --network pasta:--no-map-gw --userns=keep-id \
  --security-opt no-new-privileges --cap-drop=ALL --cpus 4 --memory 6g --pids-limit 512 \
  --read-only --tmpfs /tmp:rw,nodev,nosuid,size=1g --device /dev/dri/renderD128 \
  --volume "$here:/bench:ro" --volume "$out:/out:rw" \
  --volume "$root/.cache/viz/scroll-capture/wf-recorder:/capture-recorder:ro" \
  --volume "$bins:/inputs:ro" \
  --entrypoint /bin/bash localhost/nt-iso:latest /bench/run.sh "$1" "$2" "${5:-}"
