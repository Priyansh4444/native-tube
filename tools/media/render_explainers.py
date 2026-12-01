#!/usr/bin/env python3
"""Render the article's three explainer charts from receipts in docs/media.

- startup-gantt.png: what each client does between launch and a drawn Home (Gantt).
- scroll-budget.png: one scroll frame on the laptop's 165 Hz panel against its frame budget.

Run: python tools/media/render_explainers.py  (writes docs/media/charts/)
"""

import json
import math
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
CARD, BORDER = "#0d0d0d", "#2a2a2a"


def hexrgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) if isinstance(c, str) else c


def shade(c, k):
    """k < 1 darkens toward black; the stage is told apart by shade, the app by hue."""
    r, g, b = hexrgb(c)
    return (int(r * k), int(g * k), int(b * k))


def stages(c):
    return {"boot": shade(c, 0.28), "toolkit": shade(c, 0.45), "gpu": hexrgb(c), "data": shade(c, 0.62), "draw": (236, 236, 236)}


def panel(d, box):
    d.rounded_rectangle(box, 22, fill=CARD, outline=BORDER, width=2)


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
    runs = min(n for _, _, n in native.values())
    im, d = header(1250, "What it takes to show YouTube's Home",
                   f"Test rig · Intel GPU · saved feed + {delay} ms simulated network · median of {runs} launches")
    g = stages("#b8b8b8")
    legend(d, 64, 170, [(g["boot"], "Process start"), (g["toolkit"], "Toolkit setup"),
                        (g["gpu"], "Window and GPU setup"), (g["data"], "Fetch and parse the feed"),
                        (g["draw"], "Build and draw Home")])
    panel(d, (40, 226, W - 40, 226 + 3 * 150 + 40))
    latest = max(m["main_enter"] + m["home_loaded"] for m, _, _ in native.values())
    x0, x1, limit = 300, W - 230, max(320, 40 * math.ceil(latest / 40) + 40)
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
        STAGE = stages(APP[app])
        bar(d, sx(0), sx(m["main_enter"]), ya, h, STAGE["boot"])
        if app == "gpui":
            # GPUI's app and toolkit setup, fonts and components included, until it asks for a window
            bar(d, sx(m["main_enter"]), sx(m["window_open_requested"]), ya, h, STAGE["toolkit"])
            bar(d, sx(m["window_open_requested"]), sx(m["first_frame"]), ya, h, STAGE["gpu"])
            r_end = m["app_state_start"]
            bar(d, sx(r_end - durs["gpui_wgpu_renderer"]), sx(r_end), ya + 6, h - 12, shade(APP[app], 0.62))
            text(d, ((sx(r_end - durs["gpui_wgpu_renderer"]) + sx(r_end)) / 2, ya - 26),
                 f"GPU setup ~{durs['gpui_wgpu_renderer']:.0f} ms", 19, MUTED, anchor="ma")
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
    panel(d, (40, yc + 82, W - 40, yc + 360))
    STAGE = stages(APP["chromium"])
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
    bar(d, cs(c["navigation_start"]), cs(c["first_contentful_paint"]), ya + 150, h, STAGE["data"])
    text(d, (cs(c["first_contentful_paint"]) + 12, ya + 150), f"first paint ~{c['first_contentful_paint']:.0f} ms", 24, WHITE, "Medium")
    text(d, (cs(c["navigation_start"]) - 8, ya + 152), f"navigates at ~{c['navigation_start']:.0f}", 20, MUTED, anchor="ra")
    im.save(OUT / "startup-gantt.png")


# --------------------------------------------------------------------------- scroll budget

def scroll_budget():
    numbers = json.loads((MEDIA / "article-numbers.json").read_text())
    hs, before = numbers["real_screen"], numbers["before_update"]
    trace = json.loads((MEDIA / "wayland-frame-pacing.json").read_text())
    pacing, pacing_before = trace["apps"], trace["before_update"]["apps"]
    rows = [(app, NAME[app], hs, pacing, APP[app]) for app in ("iced", "gpui", "rune")]
    rows.append(("rune", "Rune, before its update", before, pacing_before, shade(APP["rune"], 0.5)))
    im, d = header(250 + len(rows) * 150 + 80, "Scrolling on a 165 Hz laptop screen",
                   "Time between frames, slowest 5% · lower is better · "
                   f"median of {hs['scroll_fps']['iced']['n']} runs")
    x0, x1, limit = 640, W - 330, 21
    sx = lambda ms: x0 + (x1 - x0) * ms / limit
    top = 230
    bottom = top + len(rows) * 150
    panel(d, (40, top - 70, W - 40, bottom - 10))
    for ms, label, colour in ((1000 / 165, "165 Hz budget 6.1 ms", MINT), (1000 / 60, "60 Hz 16.7 ms", "#444444")):
        d.line((sx(ms), top - 20, sx(ms), bottom - 30), fill=colour, width=3)
        text(d, (sx(ms), top - 50), label, 21, MINT if colour == MINT else DIM, anchor="ma")
    for i, (app, name, data, pace, colour) in enumerate(rows):
        y = top + i * 150
        p95, fps = data["scroll_p95_ms"][app], data["scroll_fps"][app]
        cpu, hit = data["scroll_cpu_ms_per_frame"][app], data["refreshes_hit_pct"][app]
        text(d, (64, y), name, 36 if data is hs else 30, colour, "Bold")
        text(d, (64, y + 50), f"draws ~{hit['median']:.0f}% of refreshes", 24, WHITE)
        text(d, (64, y + 84), f"~{cpu['median']:.1f} ms CPU per frame", 24, MUTED)
        bar(d, sx(0), sx(p95["median"]), y + 6, 40, colour)
        d.line((sx(p95["min"]), y + 26, sx(p95["max"]), y + 26), fill=WHITE, width=3)
        pc = pace[app]
        ty = y + 58
        bar(d, sx(0), sx(pc["compositor_answer_ms"]), ty, 16, "#5a5a5a")
        bar(d, sx(pc["compositor_answer_ms"]), sx(pc["compositor_answer_ms"] + pc["app_wait_after_answer_ms"]), ty, 16, colour)
        label = f"desktop ~{pc['compositor_answer_ms']:.0f} ms · app waits ~{pc['app_wait_after_answer_ms']:.0f} ms"
        d.rectangle((sx(0) - 4, ty + 20, sx(0) + d.textlength(label, font=font(19)) + 6, ty + 46), fill=CARD)
        text(d, (sx(0), ty + 22), label, 19, MUTED)
        lx = sx(max(p95["median"], p95["max"], pc["compositor_answer_ms"] + pc["app_wait_after_answer_ms"])) + 18
        fps_label = f"~{fps['median']:.0f} fps (range {fps['min']:.0f}–{fps['max']:.0f})"
        d.rectangle((lx - 6, y, lx + d.textlength(fps_label, font=font(22)) + 8, y + 70), fill=CARD)
        text(d, (lx, y + 2), f"~{p95['median']:.1f} ms", 30, WHITE, "Bold")
        text(d, (lx, y + 40), fps_label, 22, MUTED)
    legend(d, 64, bottom + 24, [("#5a5a5a", "Desktop ready for the next frame"), (MUTED, "App waits before drawing (one traced cycle)")])
    im.save(OUT / "scroll-budget.png")

def scroll_profile():
    """CPU per drawn frame while scrolling, split by what was running (docs/media/scroll-profile.json)."""
    prof = json.loads((MEDIA / "scroll-profile.json").read_text())["apps"]
    groups = (
        ("thumbs", "Thumbnail decoding (shared core, same code in all three)", ("Thumbnails (shared core)",)),
        ("toolkit", "Toolkit: view, layout, paint", ("Toolkit (view, paint, scene)", "Layout", "Other UI-thread work",
                                                    "NativeTube code", "Wayland and event loop")),
        ("text", "Text shaping and glyphs", ("Text (shaping, glyphs)",)),
        ("gpu", "GPU submission (wgpu + Mesa driver)", ("GPU API (wgpu)", "GPU driver (Mesa)")),
        ("libc", "Copies and allocation", ("libc (copies, allocation)", "Other threads")),
    )
    hot = {"iced": "most of its own time: text and handing work to the GPU",
           "rune": "most of its own time: rebuilding cards when a new band scrolls in",
           "gpui": "most of its own time: style, layout and hit-testing for every visible card, every frame"}
    order = sorted(prof, key=lambda a: prof[a]["cpu_ms_per_frame"])
    bench = json.loads((MEDIA / "thumbnail-resize-bench.json").read_text())["results"]
    im, d = header(250 + 3 * 150 + 90 + 330, "Where scroll CPU goes",
                   "CPU per drawn frame while scrolling, split by what was running · test rig · lower is better")
    x0, x1, limit = 300, W - 200, 4.5
    sx = lambda ms: x0 + (x1 - x0) * ms / limit
    top = 230
    panel(d, (40, top - 30, W - 40, top + 3 * 150))
    for i, app in enumerate(order):
        r = prof[app]
        y = top + i * 150
        per = r["cpu_ms_per_frame"]
        text(d, (64, y + 8), NAME[app], 36, APP[app], "Bold")
        text(d, (64, y + 56), f"~{per:.1f} ms per frame", 24, MUTED)
        x = 0.0
        colours = {"thumbs": "#5c5c5c", "toolkit": APP[app], "text": shade(APP[app], 0.62),
                   "gpu": shade(APP[app], 0.38), "libc": "#2e2e2e"}
        for key, _, layers in groups:
            ms = per * sum(r["layers_pct"].get(k, 0) for k in layers) / 100
            if ms <= 0:
                continue
            bar(d, sx(x), sx(x + ms) - 3, y + 10, 52, colours[key])
            if sx(x + ms) - sx(x) > 70:
                text(d, ((sx(x) + sx(x + ms)) / 2, y + 22), f"{ms:.1f}", 24, "#000000" if key in ("toolkit", "text") else WHITE,
                     "Bold", anchor="ma")
            x += ms
        text(d, (sx(x) + 16, y + 20), f"~{per:.1f} ms", 30, WHITE, "Bold")
        text(d, (x0, y + 74), hot[app], 21, DIM)
    legend_items = [("#5c5c5c", "Thumbnails (shared core)"), (MUTED, "Toolkit"), (shade("#b8b8b8", 0.62), "Text"),
                    (shade("#b8b8b8", 0.38), "GPU submission"), ("#2e2e2e", "Copies, allocation")]
    legend(d, 64, top + 3 * 150 + 30, legend_items)
    # The grey bar, up close: one Home thumbnail through each path (pinned benchmark).
    yt = top + 3 * 150 + 110
    text(d, (64, yt), "One Home thumbnail, three ways", 34, WHITE, "Bold")
    text(d, (64, yt + 46), "Decoded and sized for a Home card · lower is better", 22, MUTED)
    panel(d, (40, yt + 90, W - 40, yt + 90 + 3 * 56 + 30))
    ways = (("Today: resized on the CPU", "current: crop + resize 384 (image)", "#5c5c5c"),
            ("SIMD resize", "crop + resize 384 (fast_image_resize)", MINT),
            ("Let the GPU scale it", "crop, no resize (GPU scales)", MINT))
    tlimit = 4.0
    tx = lambda ms: 520 + (W - 260 - 520) * ms / tlimit
    for k, (label, key, colour) in enumerate(ways):
        ms = bench[key]["median_ms"]
        yy = yt + 112 + k * 56
        text(d, (64, yy + 4), label, 24, WHITE if k == 0 else MUTED)
        bar(d, tx(0), tx(ms), yy, 34, colour)
        text(d, (tx(ms) + 14, yy + 2), f"~{ms:.1f} ms", 26, WHITE, "Bold")
    im.save(OUT / "scroll-profile.png")


def test_setup():
    """The machine and method behind every number, as a card (the article keeps numbers out of its text)."""
    numbers = json.loads((MEDIA / "article-numbers.json").read_text())
    n = numbers["real_screen"]["window_ms"]["iced"]["n"]
    rows = (
        ("Laptop", "HP OMEN Slim 16 · Intel Core Ultra 7 255H, 16 cores · 32 GB RAM"),
        ("GPU", "Intel Arc integrated graphics for every app · the RTX card wasn't used"),
        ("Screen", "Built-in 1920×1200 panel at 165 Hz for the main table"),
        ("Test screen", "A private 1280×800 60 Hz screen in a container, for startup and CPU profiles"),
        ("System", "Omarchy (Arch Linux) · Hyprland · Wayland · plugged in, balanced power"),
        ("Data", "Rust apps: one saved feed and one 720p clip · Chromium and the opening video: live YouTube"),
        ("Runs", f"Release builds · {n} warm launches per app per test · order rotated · cold round dropped"),
        ("Summary", "Median, with the min–max spread · ties when a median falls in the best app's range"),
        ("Input", "A virtual mouse sends the same clicks and wheel notches to every app · sound muted"),
    )
    im, d = header(250 + len(rows) * 78 + 40, "How I tested", "Same laptop, same inputs, same data for every Rust app")
    top = 200
    panel(d, (40, top, W - 40, top + len(rows) * 78 + 20))
    for k, (label, value) in enumerate(rows):
        y = top + 24 + k * 78
        if k:
            d.line((64, y - 14, W - 64, y - 14), fill=GRID, width=1)
        text(d, (72, y + 8), label, 27, WHITE, "Bold")
        text(d, (330, y + 8), value, 27, MUTED)
    im.save(OUT / "test-setup.png")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    startup_gantt()
    scroll_budget()
    scroll_profile()
    test_setup()
    print("wrote startup-gantt.png, scroll-budget.png, scroll-profile.png, test-setup.png (real-screen.png: render_real_screen.py)")
