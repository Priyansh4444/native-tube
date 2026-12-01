"""Launch a fresh Chromium per round with --trace-startup, record the launch instant on the
trace clock (CLOCK_MONOTONIC) and Sway's window-map instant, and keep each trace."""
import json, os, shutil, subprocess, sys, tempfile, threading, time

rounds, url = int(sys.argv[1]), sys.argv[2]
cats = "startup,loading,navigation,toplevel,gpu,blink.user_timing,devtools.timeline,disabled-by-default-devtools.timeline,viz,cc,benchmark"

def watch_map(out, stop):
    p = subprocess.Popen(["swaymsg", "-t", "subscribe", "-m", '["window"]'], stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        ev = json.loads(line)
        if ev.get("change") == "new" and "map_ns" not in out:
            out["map_ns"] = time.monotonic_ns()
        if stop.is_set():
            break
    p.kill()

results = []
for r in range(1, rounds + 1):
    profile = tempfile.mkdtemp(prefix="nt-web-profile-")
    trace = f"/out/trace-{r}.json"
    out, stop = {}, threading.Event()
    if os.environ.get("SWAYSOCK"):  # private Sway: watch maps here; on Hyprland the host watches
        threading.Thread(target=watch_map, args=(out, stop), daemon=True).start()
    time.sleep(0.3)
    launch_ns = time.monotonic_ns()
    proc = subprocess.Popen(["chromium", "--no-sandbox", "--no-first-run", "--no-default-browser-check",
        "--disable-sync", "--disable-background-networking", "--force-dark-mode", "--mute-audio",
        "--ozone-platform=wayland", "--window-size=1280,800", "--kiosk", "--class=nttest-chromium", f"--user-data-dir={profile}",
        f"--trace-startup={cats}", f"--trace-startup-file={trace}", "--trace-startup-format=json", "--trace-startup-duration=7", url],
        stdout=subprocess.DEVNULL, stderr=open(f"/out/browser-{r}.log", "w"), start_new_session=True)
    for _ in range(200):  # the trace is written when the startup duration ends
        time.sleep(0.1)
        if os.path.exists(trace) and os.path.getsize(trace) > 0 and time.monotonic_ns() - launch_ns > 8.5e9:
            break
    time.sleep(1.0)
    stop.set()
    os.killpg(proc.pid, 15)
    try: proc.wait(5)
    except subprocess.TimeoutExpired: os.killpg(proc.pid, 9)
    shutil.rmtree(profile, ignore_errors=True)
    results.append({"round": r, "launch_ns": launch_ns, "map_ns": out.get("map_ns")})
    print(json.dumps(results[-1]), flush=True)
    time.sleep(1.5)
json.dump(results, open("/out/launch.json", "w"), indent=1)
