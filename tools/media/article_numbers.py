#!/usr/bin/env python3
"""One source of truth for every number in the X article and its charts.

Rules, applied the same way to every app:
- Warm runs only: round 1 of each rotated six-round run is the cold proxy and is excluded.
- Each derived ratio is computed per run, then summarized. For example, scroll CPU per drawn
  frame is that run's CPU seconds divided by that run's drawn frames. Ratios of medians are
  never used.
- The summary is the median, with min-max and n. Medians are robust to the one-off slow run;
  the min-max shows the spread, and nothing is silently dropped.
- The best median is highlighted. Another app ties only if its median falls inside the best app's
  min-max range, so a noisy app can't earn a tie through its spread.

Usage:
  python tools/media/article_numbers.py --extract RUN_DIR   # raw headful run -> per-run records
  python tools/media/article_numbers.py                     # records -> article-numbers.json/.md
  python tools/media/article_numbers.py --render TEMPLATE OUT   # fill {{key}} placeholders
"""

import argparse
import glob
import json
import re
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "docs/media"
RUNS = MEDIA / "headful-165-runs.json"
APPS = ("iced", "gpui", "rune")
FIELDS = ("window_ms", "home_ms", "open_ms", "switch_ms", "home_idle_pss_mib", "peak_pss_mib",
          "playback.cores", "playback.video_frames", "playback.ui_frames", "wheel.fps",
          "wheel.frame_ms_p95", "wheel.cores", "wheel.frames", "wheel.seconds",
          "perf.wheel.instructions", "perf.wheel.cycles", "perf.playback.instructions")


def get(d, path):
    for k in path.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d


def extract(run_dirs):
    runs = []
    for run_dir in run_dirs:
     for f in sorted(glob.glob(f"{run_dir}/*/*/*/round-*/sample.json")):
        d = json.loads(Path(f).read_text())
        runs.append({"session": Path(run_dir).name, "suite": d["suite"], "condition": d["condition"], "app": d["app"], "round": d["round"],
                     "failed_waits": d.get("failed_waits") or [],
                     **{k: get(d, k) for k in FIELDS}})
    meta = [json.loads((Path(d) / "setup.json").read_text()) for d in run_dirs]
    RUNS.write_text(json.dumps({
        "method": "Live Hyprland session on the laptop's own panel (eDP-1, 1920x1200 at 165 Hz, scale 1.33, "
                  "1440x900 logical window), AC power. The same saved feed and local 720p clip for every app. "
                  "Two sessions with the same binaries and settings; round 1 of each is the cold proxy and excluded. "
                  "The first session stopped during round 6.",
        "sources": [str(Path(d).resolve().relative_to(ROOT)) for d in run_dirs], "setup": meta, "runs": runs}, indent=1))
    print(f"extracted {len(runs)} runs -> {RUNS.relative_to(ROOT)}")


def summary(values):
    values = [v for v in values if isinstance(v, (int, float))]
    if not values:
        return None
    return {"median": median(values), "min": min(values), "max": max(values), "n": len(values)}


def real_screen(path=None):
    path = path or RUNS
    runs = [r for r in json.loads(path.read_text())["runs"] if r["round"] != 1]
    pick = lambda suite, cond, app: [r for r in runs if (r["suite"], r["condition"], r["app"]) == (suite, cond, app)]
    per_run = {
        # name: (suite, condition, function of one run, unit, lower_is_better, definition)
        "window_ms": ("latency", "full", lambda r: r["window_ms"], "ms", True, "launch to the desktop mapping the window"),
        "home_ms": ("latency", "full", lambda r: r["home_ms"], "ms", True, "launch to Home drawn with the saved feed"),
        "first_frame_ms": ("latency", "full", lambda r: r["open_ms"], "ms", True, "click on a video to its first frame on screen"),
        "switch_ms": ("latency", "full", lambda r: r["switch_ms"], "ms", True, "switch to another video to its first frame"),
        "home_idle_mib": ("latency", "full", lambda r: r["home_idle_pss_mib"], "MiB", True, "process-tree PSS while Home sits idle"),
        "peak_mib": ("latency", "full", lambda r: r["peak_pss_mib"], "MiB", True, "peak PSS over Home, play and switch"),
        "playback_cores": ("latency", "full", lambda r: r["playback.cores"], "cores", True, "CPU while a 720p video plays"),
        "software_playback_cores": ("software", "default", lambda r: r["playback.cores"], "cores", True, "CPU when video is forced through the app"),
        "scroll_fps": ("wheel", "off", lambda r: r["wheel.fps"], "fps", False, "frames the app drew per second while scrolling"),
        "scroll_p95_ms": ("wheel", "off", lambda r: r["wheel.frame_ms_p95"], "ms", True, "slowest 5% of frame times while scrolling"),
        "scroll_cores": ("wheel", "off", lambda r: r["wheel.cores"], "cores", True, "CPU while scrolling 27 wheel notches"),
        "scroll_cpu_ms_per_frame": ("wheel", "off", lambda r: r["wheel.cores"] * r["wheel.seconds"] * 1000 / r["wheel.frames"],
                                    "ms", True, "CPU time spent per drawn frame (this run's CPU seconds / its frames)"),
        "scroll_minstr_per_frame": ("wheel", "off", lambda r: r["perf.wheel.instructions"] / r["wheel.frames"] / 1e6,
                                    "M", True, "user-space CPU instructions per drawn frame"),
        "scroll_ginstr_per_s": ("wheel", "off", lambda r: r["perf.wheel.instructions"] / r["wheel.seconds"] / 1e9,
                                "G/s", True, "user-space CPU instructions per second of scrolling"),
        "refreshes_hit_pct": ("wheel", "off", lambda r: 100 * r["wheel.fps"] / 165, "%", False, "share of the panel's 165 refreshes per second the app drew"),
        "first_frame_prewarm_off_ms": ("latency", "off", lambda r: r["open_ms"], "ms", True, "click to first frame with the player not prepared"),
        "home_idle_prewarm_off_mib": ("latency", "off", lambda r: r["home_idle_pss_mib"], "MiB", True, "idle Home PSS with the player not prepared"),
    }
    out = {}
    for key, (suite, cond, fn, unit, lower, definition) in per_run.items():
        cells = {}
        for app in APPS:
            vals = []
            for r in pick(suite, cond, app):
                try:
                    vals.append(fn(r))
                except (TypeError, ZeroDivisionError):
                    pass
            cells[app] = summary(vals)
        best = (min if lower else max)((a for a in APPS if cells[a]), key=lambda a: cells[a]["median"])
        lo, hi = cells[best]["min"], cells[best]["max"]
        for a in APPS:
            # Tied only if this app's median falls inside the best app's own min-max range.
            cells[a]["best"] = lo <= cells[a]["median"] <= hi
        out[key] = {"unit": unit, "lower_is_better": lower, "definition": definition, "suite": f"{suite}:{cond}", **cells}
    timeouts = [f"{r['app']} {r['suite']}:{r['condition']} round {r['round']} ({r.get('session', '')})" for r in json.loads(path.read_text())["runs"] if r["failed_waits"]]
    return out, timeouts


def startup():
    data = json.loads((MEDIA / "startup-clock-runs.json").read_text())
    cond = next(c for c in data["conditions"] if c["setup"]["label"] == "startup-clock-intel-delay96")
    out = {}
    for app, rows in cond["samples"].items():
        warm = [r for r in rows if r["round"] != 1]
        out[app] = {
            "home_request_ms": summary([r["launch_ms"]["main_enter"] + r["rust_marks_ms"]["home_job_start"] for r in warm]),
            "window_mapped_ms": summary([r["compositor_map_ms"] for r in warm]),
            "home_drawn_ms": summary([r["launch_ms"]["main_enter"] + r["rust_marks_ms"]["home_loaded"] for r in warm]),
            "feed_to_home_ms": summary([r["rust_marks_ms"]["home_loaded"] - r["rust_marks_ms"]["home_feed_decoded"] for r in warm]),
        }
        if app == "gpui":
            out[app]["renderer_ms"] = summary([r["rust_durations_ms"]["gpui_wgpu_renderer"] for r in warm])
    return out


def chromium_reference():
    """Chromium on live YouTube, for the comparison card. Each value names its source because
    Chromium can't replay the saved feed: some come from the private 60 Hz test screen, some
    from the live journeys on the real 165 Hz panel (AC trials only)."""
    ref = json.loads((MEDIA / "laptop-chromium-reference.json").read_text())["metrics"]
    live = json.loads((MEDIA / "live-ten-results.json").read_text())
    trials = [t for t in live["trials"] if t["client"] == "chromium" and t["status"] == "complete"
              and (t["power"].get("ac") if isinstance(t["power"], dict) else t["power"]) == "AC"]
    rig = lambda k: summary(ref[k]["samples"])
    real = json.loads((MEDIA / "chromium-startup-real-screen.json").read_text())["milestones"]
    pick = lambda k: {kk: real[k][kk] for kk in ("median", "min", "max", "n")}
    out = {
        "window_ms": pick("window_mapped") | {"source": "real screen, fresh browser"},
        "home_ms": pick("first_contentful_paint") | {"source": "real screen, first paint of live Home"},
        "first_frame_ms": summary([t["metrics"]["open_pointer_to_picture_window_ms"] for t in trials]) | {"source": "real screen, live stream"},
        "home_idle_mib": rig("home_idle_pss_mib") | {"source": "test screen"},
        "peak_mib": summary([t["metrics"]["journey_pss_peak_mib"] for t in trials]) | {"source": "real screen, live journey"},
        "scroll_fps": dict(zip(("median", "min", "max"), ref["wheel_fps"]["summary"])) | {"n": 5, "source": "60 Hz test screen"},
    }
    cores = summary(ref["wheel_cores"]["samples"])
    out["scroll_cpu_ms_per_frame"] = {"median": cores["median"] * 1000 / out["scroll_fps"]["median"], "n": 5,
                                      "source": "test screen, median cores ÷ median fps"}
    return out


def chromium():
    m = json.loads((MEDIA / "chromium-startup-trace.json").read_text())["milestones"]
    return {k: {kk: v[kk] for kk in ("median", "min", "max", "n")} for k, v in m.items()}


def flat(numbers):
    """real.window_ms.iced -> '~100' style strings for the article template."""
    keys = {}
    for metric, cells in numbers["real_screen"].items():
        for app in APPS:
            keys[f"real.{metric}.{app}"] = cells[app]["median"]
    for app, cells in numbers["startup_rig_96ms"].items():
        for metric, s in cells.items():
            keys[f"startup.{metric}.{app}"] = s["median"]
    for metric, s in numbers["chromium_startup"].items():
        keys[f"chromium.{metric}"] = s["median"]
    for metric, s in numbers["chromium_reference"].items():
        keys[f"chromium.ref.{metric}"] = s["median"]
    real = numbers["real_screen"]
    for app in APPS:
        # Prewarm trade-off: difference of medians between separate full and off runs.
        keys[f"prewarm.idle_cost_mib.{app}"] = real["home_idle_mib"][app]["median"] - real["home_idle_prewarm_off_mib"][app]["median"]
        keys[f"prewarm.first_frame_saved_ms.{app}"] = real["first_frame_prewarm_off_ms"][app]["median"] - real["first_frame_ms"][app]["median"]
        keys[f"real.refresh_every_nth.{app}"] = 165 / real["scroll_fps"][app]["median"]
        keys[f"real.home_after_window_ms.{app}"] = real["home_ms"][app]["median"] - real["window_ms"][app]["median"]
    for name in ("idle_cost_mib", "first_frame_saved_ms"):
        vals = [keys[f"prewarm.{name}.{a}"] for a in APPS]
        keys[f"prewarm.{name}.min"], keys[f"prewarm.{name}.max"] = min(vals), max(vals)
    pacing_all = json.loads((MEDIA / "wayland-frame-pacing.json").read_text())
    for app, v in pacing_all.get("before_update", {}).get("apps", {}).items():
        keys[f"pacing.before.desktop_ms.{app}"] = v["compositor_answer_ms"]
        keys[f"pacing.before.wait_ms.{app}"] = v["app_wait_after_answer_ms"]
    before = numbers.get("before_update", {})
    for metric, cells in before.items():
        for app in APPS:
            keys[f"before.{metric}.{app}"] = cells[app]["median"]
    pacing = pacing_all["apps"]
    for app, v in pacing.items():
        keys[f"pacing.desktop_ms.{app}"] = v["compositor_answer_ms"]
        keys[f"pacing.wait_ms.{app}"] = v["app_wait_after_answer_ms"]
    foot = json.loads((MEDIA / "footprint.json").read_text())
    for app in APPS:
        keys[f"footprint.binary_mib.{app}"] = foot["stripped_mib"][app]
        keys[f"footprint.packages.{app}"] = foot["cargo_lock_packages"][app]
        keys[f"footprint.lines.{app}"] = foot["app_rust_lines"][app]
    keys["footprint.core_lines"] = foot["shared_core_rust_lines"]
    profile = json.loads((MEDIA / "scroll-profile.json").read_text())["apps"]
    thumbs = [profile[a]["layers_pct"].get("Thumbnails (shared core)", 0) for a in APPS]
    keys["profile.thumbs_pct.min"], keys["profile.thumbs_pct.max"] = min(thumbs), max(thumbs)
    for app in APPS:
        keys[f"profile.ms_per_frame.{app}"] = profile[app]["cpu_ms_per_frame"]
    bench = json.loads((MEDIA / "thumbnail-resize-bench.json").read_text())["results"]
    keys["thumbs.current_ms"] = bench["current: crop + resize 384 (image)"]["median_ms"]
    keys["thumbs.fast_ms"] = max(bench["crop + resize 384 (fast_image_resize)"]["median_ms"],
                                 bench["crop, no resize (GPU scales)"]["median_ms"])
    keys["runs.timeouts"] = len(numbers["timeouts"])
    keys["runs.n_min"] = min(c[a]["n"] for c in real.values() for a in APPS)
    keys["runs.n_max"] = max(c[a]["n"] for c in real.values() for a in APPS)
    return keys


def fmt(value, spec):
    if spec == "s":
        return f"{value / 1000:.1f}"
    digits = int(spec) if spec else (0 if abs(value) >= 10 else 1 if abs(value) >= 1 else 2)
    return f"{value:,.{digits}f}"


def render(template, out):
    keys = flat(json.loads((MEDIA / "article-numbers.json").read_text()))
    missing = []

    def sub(m):
        key, _, spec = m.group(1).partition("|")
        if key not in keys:
            missing.append(key)
            return m.group(0)
        return fmt(keys[key], spec)
    text = re.sub(r"\{\{([a-z0-9_.|]+)\}\}", sub, Path(template).read_text())
    if missing:
        raise SystemExit(f"unknown number keys: {sorted(set(missing))}")
    Path(out).write_text(text)
    print(f"rendered {out} from {template}")


def write_tables():
    real, timeouts = real_screen()
    numbers = {"rules": __doc__.split("Usage:")[0].strip(), "real_screen": real, "timeouts": timeouts,
               "startup_rig_96ms": startup(), "chromium_startup": chromium(), "chromium_reference": chromium_reference()}
    before = MEDIA / "headful-165-runs-before-update.json"
    if before.is_file():
        numbers["before_update"], numbers["before_update_timeouts"] = real_screen(before)
    (MEDIA / "article-numbers.json").write_text(json.dumps(numbers, indent=1))
    lines = ["# Article numbers", "", "Generated by `tools/media/article_numbers.py`. Do not edit by hand.", "",
             numbers["rules"].replace("\n", "\n"), "", "## Real laptop screen (165 Hz, AC)", "",
             "| Metric | Definition | iced | GPUI | Rune |", "|---|---|---:|---:|---:|"]
    for k, v in real.items():
        cell = lambda a: (f"**{fmt(v[a]['median'], '')}**" if v[a]["best"] else fmt(v[a]["median"], "")) + \
            f" {v['unit']} ({fmt(v[a]['min'], '')}–{fmt(v[a]['max'], '')}, n={v[a]['n']})"
        lines.append(f"| `{k}` ({'lower' if v['lower_is_better'] else 'higher'} is better) | {v['definition']} | "
                     + " | ".join(cell(a) for a in APPS) + " |")
    lines += ["", f"Timed-out waits (kept out of the timings, listed here): {', '.join(timeouts) or 'none'}", "",
              "Bold = best median, or a median inside the best app's range (a tie).", ""]
    (MEDIA / "article-numbers.md").write_text("\n".join(lines))
    print("wrote docs/media/article-numbers.json and article-numbers.md")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", nargs="+", metavar="RUN_DIR")
    ap.add_argument("--render", nargs=2, metavar=("TEMPLATE", "OUT"))
    a = ap.parse_args()
    if a.extract:
        extract(a.extract)
    elif a.render:
        render(*a.render)
    else:
        write_tables()
