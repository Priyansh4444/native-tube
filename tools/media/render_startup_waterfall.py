#!/usr/bin/env python3
"""Render the NativeTube launch waterfall and its companion benchmark charts."""

import argparse
import json
from pathlib import Path
from statistics import median

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
APPS = ("iced", "GPUI", "Rune")
APP_COLORS = ("#4fd1ff", "#ffb547", "#b98cff")
WHITE, MUTED, GRID, MINT = "#ffffff", "#b6b6b6", "#303030", "#4fe3b0"
RUST, WINDOW, FETCH, PUT = "#e0e0e0", "#4fd1ff", "#b98cff", "#4fe3b0"
FEED = "#e8aa65"
W = 1520
LEFT = 66


def evidence(name):
    return json.loads((ROOT / "docs/media" / name).read_text())


def label(draw, x, y, text, size=29, fill=WHITE, *, bold=False, anchor="la"):
    weight = "Bold" if bold else "Regular"
    face = ImageFont.truetype(ROOT / "assets/fonts" / f"GoogleSans-{weight}.ttf", size)
    draw.text((x, y), text, fill=fill, font=face, anchor=anchor)


def chart(height, title, subtitle):
    image = Image.new("RGB", (W, height), "#000000")
    draw = ImageDraw.Draw(image)
    label(draw, LEFT, 40, title, 54, bold=True)
    label(draw, LEFT, 118, subtitle, 29, MUTED)
    return image, draw


def legend(draw, y, items):
    x = LEFT
    for color, text in items:
        draw.rounded_rectangle((x, y + 7, x + 20, y + 27), 4, fill=color)
        label(draw, x + 31, y, text, 25, MUTED)
        x += 66 + draw.textlength(text, font=ImageFont.truetype(
            ROOT / "assets/fonts/GoogleSans-Regular.ttf", 25))
    return x


def panel_axis(draw, x, width, limit, step, top, bottom):
    for value in range(0, limit + 1, step):
        px = x + value * width / limit
        draw.line((px, top, px, bottom), fill=GRID, width=2)
        label(draw, px, bottom + 8, str(value), 23, MUTED, anchor="ma")


def segment(draw, x, y, width, color, height=18):
    draw.rectangle((x, y, x + width, y + height), fill=color)


def mark(draw, x, y, fill, radius=7):
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=fill)


def render_waterfall(out):
    clock = next(g for g in evidence("startup-clock-runs.json")["conditions"]
                 if g["setup"]["label"] == "startup-clock-intel-delay96")
    image, draw = chart(951, "What runs before Home is ready?",
                        "Intel laptop · desktop uses OpenGL ES · saved feed with 96 ms response delay")
    legend_end = legend(draw, 171, ((RUST, "OS launch to Rust"), (WINDOW, "App and window setup"),
                                  (FEED, "Fetch and parse feed"), (PUT, "Feed data to Home draw")))
    mark(draw, legend_end + 10, 188, WHITE)
    label(draw, legend_end + 30, 171, "Window ready", 25, MUTED)
    x, width, limit = 326, 1060, 330
    axis = lambda t: x + t * width / limit
    panel_axis(draw, x, width, limit, 50, 232, 790)
    label(draw, 1451, 800, "ms", 23, MUTED, anchor="ra")

    for i, app in enumerate(APPS):
        samples = [row for row in clock["samples"][app.lower()] if row["round"] > 1]
        assert len(samples) == 5
        main, first, home = (median(s["launch_ms"][k] for s in samples)
                             for k in ("main_enter", "first_frame", "home_loaded"))
        start, decoded = (median(s["launch_ms"]["main_enter"] +
                                 s["rust_marks_ms"][key] - s["rust_marks_ms"]["main_enter"]
                                 for s in samples)
                          for key in ("home_job_start", "home_feed_decoded"))
        mapped = median(s["compositor_map_ms"] for s in samples)
        assert 0 < main < first and main < start < decoded <= home
        y = 246 + i * 185
        label(draw, LEFT, y, app, 37, APP_COLORS[i], bold=True)
        label(draw, LEFT, y + 58, "App startup", 26, MUTED)
        label(draw, LEFT, y + 111, "Home feed", 26, MUTED)
        segment(draw, x, y + 66, axis(main) - x, RUST)
        segment(draw, axis(main), y + 66, axis(first) - axis(main), WINDOW)
        mark(draw, axis(mapped), y + 75, WHITE)
        label(draw, max(axis(first), axis(mapped)) + 18, y + 57, f"~{mapped:.0f} ms window ready", 23)
        segment(draw, axis(start), y + 120, axis(decoded) - axis(start), FEED)
        segment(draw, axis(decoded), y + 120, axis(home) - axis(decoded), PUT)
        label(draw, axis(home) + 15, y + 111, f"~{home:.0f} ms Home", 23)
        label(draw, axis(start), y + 145, f"~{start:.0f} request", 20, MUTED)
        label(draw, axis(decoded), y + 145, f"~{decoded:.0f} parsed", 20, MUTED, anchor="ma")

    label(draw, LEFT, 857, "Blue ends at the app’s first UI draw marker. The dot is when the desktop registered the window.", 26, MUTED)
    label(draw, LEFT, 894, "Each edge is a median of five warm runs. Feed fetch and parsing share one measured interval.", 24, MUTED)
    image.save(out / "StartupWaterfall.png")


def render_first_pixels(out):
    traces = {g["label"]: g for g in evidence("wayland-startup-diagnostic.json")["conditions"]}
    configs = (("Intel · OpenGL ES", "trace-wayland-intel"),
               ("Intel · Vulkan", "trace-wayland-intel-vulkan"),
               ("RTX 5070 · Vulkan", "trace-wayland-rtx"))
    image, draw = chart(1240, "GPUI’s last stage, shown on its own",
                        "From the first Wayland window request until the app sends pixels · shorter is earlier")
    legend(draw, 170, ((WINDOW, "Before app sends window setup"),
                       (FETCH, "Desktop reply and app confirmation"),
                       (PUT, "From confirmation to first pixels")))
    x, width, limit = 326, 1010, 260
    axis = lambda value: x + value * width / limit
    panel_axis(draw, x, width, limit, 50, 236, 1005)
    for i, (title, name) in enumerate(configs):
        y = 226 + 258 * i
        label(draw, LEFT, y, title, 28, WHITE, bold=True)
        remaining = None
        for j, app in enumerate(APPS):
            rows = [s["relative_ms"] for s in traces[name]["samples"]
                    if s["app"] == app.lower() and s["round"] > 1]
            assert len(rows) == 2
            first, reply, pixels = (median(r[key] for r in rows) for key in (
                "initial_empty_commit", "configure_ack", "first_buffer_commit"))
            assert 0 <= first <= reply <= pixels < limit
            line = y + 51 + 46 * j
            label(draw, LEFT, line, app, 27, APP_COLORS[j], bold=True, anchor="lm")
            for start, stop, color in zip((0, first, reply), (first, reply, pixels),
                                          (WINDOW, FETCH, PUT), strict=True):
                segment(draw, axis(start), line - 9, axis(stop) - axis(start), color)
            label(draw, axis(pixels) + 15, line, f"~{pixels:.0f} ms", 25, MUTED, anchor="lm")
            if app == "GPUI":
                remaining = pixels - reply
        line = y + 200
        label(draw, LEFT, line, "GPUI · model only", 26, "#ffb547", anchor="lm")
        draw.rectangle((x, line - 8, axis(remaining), line + 8), outline="#ffb547", width=2)
        label(draw, axis(remaining) + 15, line, f"~{remaining:.0f} ms", 25, "#ffb547", anchor="lm")

    label(draw, 1400, 1014, "ms", 23, MUTED)
    label(draw, LEFT, 1072, "Outline = GPUI with blue and purple set to zero. The real window still needs both stages.", 27, "#ffb547")
    label(draw, LEFT, 1109, "GPUI already did graphics setup in blue. The green portions don’t represent the same work across apps.", 25, MUTED)
    label(draw, LEFT, 1146, "The outline is an illustration, not a forecast. Measured bars use median timestamps from two warm traces.", 25, MUTED)
    label(draw, LEFT, 1183, "Recording the Wayland messages can change timings.", 24, MUTED)
    image.save(out / "GPUIFirstPixelsModel.png")


def render_strengths(out):
    results = evidence("local-ten-updated.json")["summary"]
    image, draw = chart(890, "Where each app did well on the laptop",
                        "Intel graphics · medians of ten warm saved-input runs per app · lower is better")
    panels = (
        ("Home idle RAM", "At rest with the player prewarmed", "home_idle_pss_mib", 1, 0, "MiB", 350),
        ("Peak RAM during playback", "Home, play and switch", "peak_pss_mib", 1, 0, "MiB", 350),
        ("CPU work per scroll frame", "Millions of completed CPU instructions", "wheel_instructions_per_frame", 1e6, 1, "M", 18),
        ("Click to first video frame", "720p clip · player prewarmed · near-tie of ~2 ms", "open_ms", 1, 0, "ms", 95),
    )
    for i, (title, note, key, unit, digits, suffix, limit) in enumerate(panels):
        x, y = LEFT + (i % 2) * 704, 178 + (i // 2) * 310
        label(draw, x, y, title, 33, bold=True)
        label(draw, x, y + 47, note, 23, MUTED)
        values = [results[app.lower()][key] for app in APPS]
        assert all(result["n"] == 10 for result in values)
        shown = [round(v["median"] / unit, digits) for v in values]
        for j, (app, value) in enumerate(zip(APPS, shown, strict=True)):
            line = y + 106 + j * 54
            label(draw, x, line, app, 26, APP_COLORS[j], bold=True, anchor="lm")
            length = value / limit * 401
            segment(draw, x + 105, line - 11, length, APP_COLORS[j], 22)
            emphasize = key != "open_ms" and value == min(shown)
            label(draw, x + 118 + length, line, f"~{value:.{digits}f} {suffix}", 24,
                  MINT if emphasize else WHITE, anchor="lm")
    label(draw, LEFT, 808, "Mint marks the lowest in the highlighted panels. While scrolling, iced had 12 cards ready and Rune had 15.", 24, MUTED)
    label(draw, LEFT, 845, "RAM counts each process’s share of shared memory. Bars start at zero within each panel.", 24, MUTED)
    image.save(out / "LaptopStrengths.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory for the three PNG charts")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    render_waterfall(args.output)
    render_first_pixels(args.output)
    render_strengths(args.output)


if __name__ == "__main__":
    main()
