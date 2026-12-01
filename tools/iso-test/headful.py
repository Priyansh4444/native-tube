#!/usr/bin/env python3
"""Run tools/iso-test/fair.py on the live Hyprland session: the laptop's real panel instead of a
headless output. Apps open on a free workspace on the focused monitor, window-map times come from
Hyprland's event socket, and input is the apps' own scripted autopilot (no cursor movement).

Guards: stops when AC power drops; marks a trial invalid if the window or focus leaves the test
workspace. The original workspace is focused again at the end.

Example (from the repo root, owner away from the keyboard):
  python tools/iso-test/headful.py OUT --bin-dir .cache/media/target/UPDATED \\
      --fixtures .cache/fixtures --clip .cache/test-clip-720p30.mp4 --rounds 6 \\
      --slots latency:full wheel:off latency:default latency:off wheel:full software:default \\
      --max-load 4 --max-wait 180 --label hyprland-ac-native-full \\
      --env VK_DRIVER_FILES=/usr/share/vulkan/icd.d/intel_icd.json
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/iso-test"))
import fair  # noqa: E402


def query(name):
    return json.loads(subprocess.check_output(["hyprctl", "-j", name], timeout=4))


def focus(ws):
    subprocess.run(["hyprctl", "dispatch", f'hl.dsp.focus({{workspace = "{ws}"}})'],
                   check=True, stdout=subprocess.DEVNULL)


def guard():
    m = fair.machine()
    if m["ac"] is not True:
        raise SystemExit("AC power disconnected. Subsequent trials stopped.")
    return m


class WindowWatcher:
    """Same interface fair.py expects: pid -> monotonic map time, from Hyprland's openwindow events."""

    def __init__(self):
        self.mapped, self.addresses = {}, {}
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(str(Path(os.environ["XDG_RUNTIME_DIR"]) / "hypr" /
                              os.environ["HYPRLAND_INSTANCE_SIGNATURE"] / ".socket2.sock"))
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        with self.sock.makefile() as f:
            for line in f:
                if not line.startswith("openwindow>>"):
                    continue
                stamp = time.monotonic()
                address, _, cls, _ = line.rstrip().split(">>", 1)[1].split(",", 3)
                if not cls.startswith("nttest-"):
                    continue
                for client in query("clients"):
                    if client["address"] == "0x" + address:
                        self.addresses[client["pid"]] = client
                        self.mapped[client["pid"]] = stamp


def rect(pid):
    for c in query("clients"):
        if c["pid"] == pid:
            return dict(zip(("x", "y", "width", "height"), c["at"] + c["size"], strict=True)) | {"workspace": c["workspace"]["id"]}
    return None


def sample_display(out, stop):
    while not stop.is_set():
        row = {"at": time.time(), "ac": fair.machine()["ac"],
               "monitors": [{k: m.get(k) for k in ("name", "width", "height", "scale", "refreshRate", "vrr")}
                            | {"workspace": m["activeWorkspace"]["id"]} for m in query("monitors")]}
        with open(out / "display-samples.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")
        stop.wait(30)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    original_ws = query("activeworkspace")["id"]
    occupied = {w.get("id") for w in query("workspaces")}
    ws = 90
    while ws in occupied:
        ws += 1
    fair.write_json(out / "desktop.json", {"compositor": "live Hyprland", "workspace": ws, "monitors": query("monitors"),
                                          "power": guard(), "display": os.environ["WAYLAND_DISPLAY"]})
    fair.WindowWatcher = WindowWatcher
    fair.window_rect = rect
    run, gate = fair.app_run, fair.wait_for_load

    def checked_gate(*a, **k):
        guard()
        value = gate(*a, **k)
        guard()
        return value

    def checked_run(*a, **k):
        guard()
        if query("activeworkspace")["id"] != ws:
            raise SystemExit("Desktop switched away from the test workspace.")
        result = run(*a, **k)
        if (result.get("window_rect") or {}).get("workspace") != ws or query("activeworkspace")["id"] != ws:
            result["headful_invalid"] = "Window or focus left the test workspace"
        guard()
        return result

    fair.wait_for_load, fair.app_run = checked_gate, checked_run
    os.environ["WLR_RENDERER"] = "live-hyprland"
    os.environ["NT_ISO_RENDER"] = "intel"
    stop = threading.Event()
    threading.Thread(target=sample_display, args=(out, stop), daemon=True).start()
    try:
        focus(ws)
        fair.main()
    finally:
        stop.set()
        if query("activeworkspace")["id"] == ws:
            focus(original_ws)


if __name__ == "__main__":
    main()
