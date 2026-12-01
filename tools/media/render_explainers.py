#!/usr/bin/env python3
"""Render the article's three explainer charts from receipts in docs/media.

- startup-gantt.png: what each client does between launch and a drawn Home (Gantt).
- scroll-budget.png: one scroll frame on the laptop's 165 Hz panel against its frame budget.
- real-screen.png: the matched comparison on the real panel, ranges shown, ties highlighted.

Run: python tools/media/render_explainers.py  (writes docs/media/charts/)
"""

import json
from pathlib import Path
from statistics import median

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "docs/media"
OUT = MEDIA / "charts"
FONT = ROOT / "assets/fonts"
BG, PANEL, GRID = "#000000", "#111111", "#2a2a2a"
WHITE, MUTED, DIM, MINT = "#ffffff", "#b6b6b6", "#7a7a7a", "#4fe3b0"
APP = {"iced": "#4fd1ff", "gpui": "#ffb547", "rune": "#b98cff", "chromium": "#8ab4f8"}
NAME = {"iced": "iced", "gpui": "GPUI", "rune": "Rune", "chromium": "Chromium"}
STAGE = {"boot": "#5a5a5a", "toolkit": "#9a9a9a", "unknown": "#3a3a3a", "gpu": "#4fd1ff",
         "data": "#b98cff", "draw": "#4fe3b0", "net": "#6f5aa8"}
W = 1600


def font(size, weight="Regular"):
    return ImageFont.truetype(FONT / f"GoogleSans-{weight}.ttf", size)


def text(d, xy, s, size=26, fill=WHITE, weight="Regular", anchor="la"):
    d.text(xy, s, fill=fill, font=font(size, weight), anchor=anchor)


def header(h, title, subtitle):
    im = Image.new("RGB", (W, h), BG)
    d = ImageDraw.Draw(im)
    text(d, (64, 44), title, 52, weight="Bold")
    text(d, (64, 116), subtitle, 27, MUTED)
    return im, d


def legend(d, x, y, items):
    for color, label in items:
        d.rounded_rectangle((x, y + 6, x + 22, y + 28), 5, fill=color)
        text(d, (x + 32, y), label, 24, MUTED)
        x += 70 + d.textlength(label, font=font(24))


def bar(d, x0, x1, y, h, color, outline=None):
    if x1 - x0 < 2:
        x1 = x0 + 2
    d.rounded_rectangle((x0, y, x1, y + h), 6, fill=color, outline=outline, width=2 if outline else 0)


def diamond(d, x, y, r, fill):
    d.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], fill=fill, outline=BG)


def axis(d, x0, x1, y_top, y_bot, limit, step, unit="ms"):
    for v in range(0, limit + 1, step):
        px = x0 + (x1 - x0) * v / limit
        d.line((px, y_top, px, y_bot), fill=GRID, width=2)
        text(d, (px, y_bot + 10), f"{v}" + (f" {unit}" if v == limit else ""), 21, DIM, anchor="ma")


# --------------------------------------------------------------------------- startup Gantt

def startup_medians():
    data = json.loads((MEDIA / "startup-clock-runs.json").read_text())
    cond = next(c for c in data["conditions"] if c["setup"]["label"] == "startup-clock-intel-delay96")
    out = {}
    for app, rows in cond["samples"].items():
        warm = [r for r in rows if r["round"] != 1]
        main = median(r["launch_ms"]["main_enter"] for r in warm)
        marks = {}
        for key in {k for r in warm for k in r["rust_marks_ms"]}:
            marks[key] = median(r["rust_marks_ms"][key] for r in warm if key in r["rust_marks_ms"]) + main
        marks["main_enter"] = main
        marks["window_mapped"] = median(r["compositor_map_ms"] for r in warm)
        durs = {k: median(r["rust_durations_ms"][k] for r in warm if k in r.get("rust_durations_ms", {}))
                for k in {k for r in warm for k in r.get("rust_durations_ms", {})}}
        out[app] = (marks, durs, len(warm))
    return out, int(cond["setup"]["fixture_delay_ms"])


def startup_gantt():
    native, delay = startup_medians()
    chrome = json.loads((MEDIA / "chromium-startup-trace.json").read_text())["milestones"]
    c = {k: v["median"] for k, v in chrome.items()}
    im, d = header(1220, "What it takes to show YouTube's Home",
                   f"Test rig · Intel GPU · saved feed + {delay} ms simulated network · median of 5 launches")
    legend(d, 64, 170, [(STAGE["boot"], "Process start"), (STAGE["toolkit"], "Toolkit setup"),
                        (STAGE["gpu"], "Window and GPU setup"), (STAGE["data"], "Fetch and parse the feed"),
                        (STAGE["draw"], "Build and draw Home")])
    x0, x1, limit = 300, W - 230, 320
    sx = lambda ms: x0 + (x1 - x0) * ms / limit
    top = 250
    axis(d, x0, x1, top - 10, top + 3 * 150 - 30, limit, 40)
    for i, app in enumerate(("iced", "rune", "gpui")):
        m, durs, n = native[app]
        y = top + i * 150
        text(d, (64, y + 4), NAME[app], 34, APP[app], "Bold")
        text(d, (64, y + 50), "window", 21, DIM)
        text(d, (64, y + 86), "Home data", 21, DIM)
        ya, yb, h = y + 44, y + 80, 28
        bar(d, sx(0), sx(m["main_enter"]), ya, h, STAGE["boot"])
        if app == "gpui":
            bar(d, sx(m["main_enter"]), sx(m["font_registration_start"]), ya, h, STAGE["unknown"], outline="#5a5a5a")
            bar(d, sx(m["font_registration_start"]), sx(m["window_open_requested"]), ya, h, STAGE["toolkit"])
            bar(d, sx(m["window_open_requested"]), sx(m["first_frame"]), ya, h, STAGE["gpu"])
            r_end = m["app_state_start"]
            bar(d, sx(r_end - durs["gpui_wgpu_renderer"]), sx(r_end), ya + 6, h - 12, "#1f86b0")
            text(d, (sx(m["main_enter"]) + 6, ya - 26), "untimed", 19, DIM)
            text(d, ((sx(r_end - durs["gpui_wgpu_renderer"]) + sx(r_end)) / 2, ya - 26),
                 f"renderer ~{durs['gpui_wgpu_renderer']:.0f} ms", 19, MUTED, anchor="ma")
        else:
            bar(d, sx(m["main_enter"]), sx(m["toolkit_enter"]), ya, h, STAGE["toolkit"])
            bar(d, sx(m["toolkit_enter"]), sx(m["first_frame"]), ya, h, STAGE["gpu"])
        diamond(d, sx(m["window_mapped"]), ya + h / 2, 11, WHITE)
        start, fed, home = m["home_job_start"], m["home_feed_decoded"], m["home_loaded"]
        bar(d, sx(start), sx(fed), yb, h, STAGE["data"])
        bar(d, sx(fed), sx(home), yb, h, STAGE["draw"])
        text(d, (sx(home) + 12, yb), f"Home ~{home:.0f} ms", 24, WHITE, "Medium")
        text(d, (sx(start) - 8, yb + 2), f"asks at ~{start:.0f}", 20, MUTED, anchor="ra")
    y = top + 3 * 150 + 20
    diamond(d, 74, y + 13, 10, WHITE)
    text(d, (94, y), "window shows on screen", 21, MUTED)


    # Chromium on its own scale, so it doesn't squash the native bars.
    yc = y + 80
    d.line((64, yc - 30, W - 64, yc - 30), fill=GRID, width=2)
    text(d, (64, yc), "Chromium, same laptop, live YouTube", 34, APP["chromium"], "Bold")
    text(d, (64, yc + 46), "Own scale · real network · median of 5 launches", 22, MUTED)
    cx0, cx1, climit = 300, W - 80, 1000
    cs = lambda ms: cx0 + (cx1 - cx0) * ms / climit
    rows = [("browser", 110), ("GPU process", 160), ("window", 210), ("page", 260)]
    axis(d, cx0, cx1, yc + 96, yc + 306, climit, 100)
    for label, dy in rows:
        text(d, (64, yc + dy), label, 21, DIM)
    ya, h = yc + 104, 28
    bar(d, cs(0), cs(c["browser_main"]), ya, h, STAGE["boot"])
    bar(d, cs(c["browser_main"]), cs(c["profile_created"]), ya, h, STAGE["toolkit"])
    text(d, ((cs(c["browser_main"]) + cs(c["profile_created"])) / 2, ya - 26), "browser + profile", 19, MUTED, anchor="ma")
    bar(d, cs(c["gpu_process_main"]), cs(c["first_browser_frame"]), ya + 50, h, STAGE["gpu"])
    diamond(d, cs(c["window_mapped"]), ya + 100 + h / 2, 11, WHITE)
    text(d, (cs(c["window_mapped"]) + 18, ya + 100), f"~{c['window_mapped']:.0f} ms", 22, MUTED)
    bar(d, cs(c["navigation_start"]), cs(c["first_contentful_paint"]), ya + 150, h, APP["chromium"])
    text(d, (cs(c["first_contentful_paint"]) + 12, ya + 150), f"first paint ~{c['first_contentful_paint']:.0f} ms", 24, WHITE, "Medium")
    text(d, (cs(c["navigation_start"]) - 8, ya + 152), f"navigates at ~{c['navigation_start']:.0f}", 20, MUTED, anchor="ra")
    im.save(OUT / "startup-gantt.png")


# --------------------------------------------------------------------------- scroll budget

def scroll_budget():
    hs = json.loads((MEDIA / "article-numbers.json").read_text())["real_screen"]
    pacing = json.loads((MEDIA / "wayland-frame-pacing.json").read_text())["apps"]
    runs = [r for r in json.loads((MEDIA / "headful-165-runs.json").read_text())["runs"]
            if (r["suite"], r["condition"], r["app"]) == ("wheel", "off", "gpui") and r["round"] != 1]
    slow = sum(1 for r in runs if r["wheel.fps"] < 0.6 * hs["scroll_fps"]["gpui"]["median"])
    im, d = header(760, "Scrolling on a 165 Hz laptop screen",
                   "Time between frames, slowest 5% · lower is better · "
                   f"median of {hs['scroll_fps']['iced']['n']} runs")
    budget = 1000 / 165
    x0, x1, limit = 640, W - 330, 22
    sx = lambda ms: x0 + (x1 - x0) * ms / limit
    top = 230
    reruns = {"iced": "Draw only", "gpui": "View + Layout + Draw", "rune": "Draw only"}
    cards = {"iced": 12, "gpui": 12, "rune": 15}
    for ms, label, color in ((budget, "165 Hz budget 6.1 ms", MINT), (1000 / 60, "60 Hz budget 16.7 ms", "#444444")):
        d.line((sx(ms), top - 20, sx(ms), top + 3 * 150 - 30), fill=color, width=3)
        text(d, (sx(ms), top - 50), label, 21, MINT if color == MINT else DIM, anchor="ma")
    for i, app in enumerate(("iced", "gpui", "rune")):
        y = top + i * 150
        p95, fps = hs["scroll_p95_ms"][app], hs["scroll_fps"][app]
        cpu = hs["scroll_cpu_ms_per_frame"][app]
        hit = hs["refreshes_hit_pct"][app]
        text(d, (64, y), NAME[app], 36, APP[app], "Bold")
        text(d, (64, y + 50), f"draws ~{hit['median']:.0f}% of refreshes", 24, WHITE)
        text(d, (64, y + 84), f"~{cpu['median']:.1f} ms CPU per frame", 24, MUTED)
        bar(d, sx(0), sx(p95["median"]), y + 6, 40, APP[app])
        d.line((sx(p95["min"]), y + 26, sx(p95["max"]), y + 26), fill=WHITE, width=3)
        pc = pacing[app]
        ty = y + 58
        bar(d, sx(0), sx(pc["compositor_answer_ms"]), ty, 16, "#5a5a5a")
        bar(d, sx(pc["compositor_answer_ms"]), sx(pc["compositor_answer_ms"] + pc["app_wait_after_answer_ms"]), ty, 16, APP[app])
        label = f"desktop ~{pc['compositor_answer_ms']:.0f} ms · app waits ~{pc['app_wait_after_answer_ms']:.0f} ms"
        d.rectangle((sx(0) - 4, ty + 20, sx(0) + d.textlength(label, font=font(19)) + 6, ty + 46), fill=BG)
        text(d, (sx(0), ty + 22), label, 19, MUTED)
        lx = sx(max(p95["median"], p95["max"])) + 18
        text(d, (lx, y + 2), f"~{p95['median']:.1f} ms", 30, WHITE, "Bold")
        text(d, (lx, y + 40), f"~{fps['median']:.0f} fps (range {fps['min']:.0f}–{fps['max']:.0f})", 22, MUTED)
    yb = top + 3 * 150 - 20
    legend(d, 64, yb + 34, [("#5a5a5a", "Desktop ready for the next frame"), (MUTED, "App waits before drawing (one traced cycle)")])
    im.save(OUT / "scroll-budget.png")


# --------------------------------------------------------------------------- real-screen card

def real_screen():
    hs = json.loads((MEDIA / "article-numbers.json").read_text())["real_screen"]
    rows = [("Window appears", "window_ms", "ms", 0, True), ("Home ready", "home_ms", "ms", 0, True),
            ("Click to first frame", "first_frame_ms", "ms", 0, True),
            ("Home idle memory", "home_idle_mib", "MiB", 0, True),
            ("Playback peak memory", "peak_mib", "MiB", 0, True),
            ("Scroll frame rate", "scroll_fps", "fps", 0, False),
            ("Scroll CPU per frame", "scroll_cpu_ms_per_frame", "ms", 1, True),
            ("Video playback CPU", "playback_cores", "cores", 2, True)]
    im, d = header(150 + 110 + len(rows) * 96 + 120, "On the real laptop screen",
                   "165 Hz panel · same saved feed and clip · median of 10 runs")
    cols = {"iced": 760, "gpui": 1090, "rune": 1420}
    y = 190
    text(d, (64, y), "Metric", 26, DIM, "Medium")
    for app, x in cols.items():
        text(d, (x, y), NAME[app], 30, APP[app], "Bold", anchor="ra")
    y += 64
    for label, key, unit, digits, lower in rows:
        m = hs[key]
        d.rounded_rectangle((48, y - 12, W - 48, y + 76), 12, fill=PANEL)
        text(d, (72, y), label, 30, WHITE, "Medium")
        text(d, (72, y + 40), "lower is better" if lower else "higher is better", 20, DIM)
        for app, x in cols.items():
            v = m[app]
            tie = v["best"]  # best median, or a range overlapping it (computed in article_numbers.py)
            color = MINT if tie else WHITE
            text(d, (x, y), f"~{v['median']:.{digits}f} {unit}", 32, color, "Bold" if tie else "Regular", anchor="ra")
            text(d, (x, y + 42), f"{v['min']:.{digits}f}–{v['max']:.{digits}f}", 21, "#9a9a9a", anchor="ra")
        y += 96
    text(d, (64, y + 20), "Mint = best or tied · grey = min–max", 22, "#c8c8c8")
    im.save(OUT / "real-screen.png")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    startup_gantt()
    scroll_budget()
    real_screen()
    print("wrote", ", ".join(p.name for p in (OUT / "startup-gantt.png", OUT / "scroll-budget.png", OUT / "real-screen.png")))
