#!/usr/bin/env python3
"""Chromium startup trace on the live Hyprland panel (owner away). Runs the nt-iso Chromium with
its startup trace against the host's Wayland socket, and records Hyprland's window-map instant on
the same CLOCK_MONOTONIC clock. Usage: python tools/iso-test/web-headful.py OUT [ROUNDS]"""
import json, os, socket, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
out = Path(sys.argv[1]).resolve(); out.mkdir(parents=True, exist_ok=True)
rounds = sys.argv[2] if len(sys.argv) > 2 else "6"
q = lambda n: json.loads(subprocess.check_output(["hyprctl", "-j", n], timeout=4))
original = q("activeworkspace")["id"]
ws = 90
while ws in {w.get("id") for w in q("workspaces")}:
    ws += 1
maps = []

def watch():
    s = socket.socket(socket.AF_UNIX)
    s.connect(str(Path(os.environ["XDG_RUNTIME_DIR"]) / "hypr" / os.environ["HYPRLAND_INSTANCE_SIGNATURE"] / ".socket2.sock"))
    for line in s.makefile():
        if line.startswith("openwindow>>") and ",nttest-chromium," in line:
            maps.append(time.monotonic_ns())

threading.Thread(target=watch, daemon=True).start()
subprocess.run(["hyprctl", "dispatch", f'hl.dsp.focus({{workspace = "{ws}"}})'], check=True, stdout=subprocess.DEVNULL)
display = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
try:
    subprocess.run(["podman", "run", "--rm", "--network", "pasta:--no-map-gw", "--userns=keep-id",
        "--security-opt", "no-new-privileges", "--cap-drop=ALL", "--memory", "6g", "--read-only",
        "--tmpfs", "/tmp:rw,nodev,nosuid,size=1g", "--device", "/dev/dri/renderD128",
        "--volume", f"{display}:/run/nt-wayland:ro", "--volume", f"{ROOT}/tools/iso-test/web-startup:/bench:ro",
        "--volume", f"{out}:/out:rw", "--env", f"ROUNDS={rounds}",
        "--entrypoint", "/bin/bash", "localhost/nt-iso:latest", "/bench/run-headful.sh"], check=True)
finally:
    if q("activeworkspace")["id"] == ws:
        subprocess.run(["hyprctl", "dispatch", f'hl.dsp.focus({{workspace = "{original}"}})'], stdout=subprocess.DEVNULL)
launches = json.loads((out / "launch.json").read_text())
for r in launches:  # first map after each launch
    r["map_ns"] = next((m for m in maps if m > r["launch_ns"]), None)
(out / "launch.json").write_text(json.dumps(launches, indent=1))
(out / "desktop.json").write_text(json.dumps({"compositor": "live Hyprland", "workspace": ws, "monitors": q("monitors")}, indent=1))
print(json.dumps([{"round": r["round"], "map_ms": (r["map_ns"] - r["launch_ns"]) / 1e6 if r["map_ns"] else None} for r in launches]))
