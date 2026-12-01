#!/usr/bin/env python3
"""Compose the four-way walkthrough reel from tools/iso-test/four-way recordings.

Layout: a 2x2 grid with iced, GPUI and Rune, and Chromium in the bottom right. The four
recordings are cut into the same four stages (scroll, search, open a video, go back and open a
second video), and every stage starts on the same instant in all four quadrants: the scroll's
first wheel notch, or the click that starts the stage. Each quadrant then plays in real time.

On screen:
- a counter per quadrant that runs from the click and freezes when that app is done, then turns
  the app's colour; the first app done gets a mint ring and a "fastest" tag;
- the input itself: a ripple where the virtual pointer clicked, and a wheel chip while scrolling;
- an end card with every stage's filmed result, the best one in mint.

Anchors come from the recording: clock-pair (wall and monotonic clocks read together just before
the recorder started), receipt.json scroll.start_epoch_ms, and the click row of each stage's
timer CSV. Finish times come from the timer's own frames, captured with the same clock:
- search: the first frame after the click that already matches the settled results;
- open: the first frame whose video area matches the first-picture template (templates.npz);
- second video: the first non-black picture in the video area after the page changed.
Scroll shows the CPU cores the client used during the 27 wheel notches (receipt.json).

Usage: python tools/viz/four_way_reel.py RECORDING_DIR OUT.mp4 [--receipts OUT.json]
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONT = ROOT / "assets/fonts"
APPS = (("iced", (79, 209, 255)), ("gpui", (255, 181, 71)), ("rune", (185, 140, 255)), ("chromium", (157, 202, 255)))
NAME = {"iced": "iced", "gpui": "GPUI", "rune": "Rune", "chromium": "Chromium"}
MINT = (79, 227, 176)
# stage, title, quadrant label, seconds shown after the anchor
STAGES = (("scroll", "Scroll the results", "Mouse wheel · CPU used", 3.0),
          ("search", "Search", "Click → results drawn", 1.5),
          ("open", "Open a video", "Click → first picture", 1.5),
          ("switch", "Back, then open a second video", "Click → first picture", 1.4))
BEFORE = 0.35
# Slow motion per stage: a click stage is over in well under a second, so it plays at a third of
# real speed; the scroll at half. Counters and freeze points stay in real milliseconds.
SLOW = {"scroll": 2, "search": 3, "open": 3, "switch": 3}
W, GRID, BAND, QW, QH, SCALE = 1920, 1200, 120, 960, 600, 0.75   # quadrants show the 1280x800 screen at 0.75
H = GRID + BAND                                            # a title band under the grid
TEMPLATES = Path(__file__).resolve().parents[2] / "tools/iso-test/four-way/templates.npz"


# ---- measurements from the recording ----------------------------------------------------------

def timer(run, stage):
    shape = (128, 255, 3) if stage == "search" else (70, 95, 3)
    frames = np.fromfile(run / f"{stage}.rgb", np.uint8).reshape(-1, *shape).astype(np.float32)
    rows = [line.split(",") for line in (run / f"{stage}.csv").read_text().split()]
    presented = np.array([int(r[2]) for r in rows if r[0] == "frame"])
    click = next(int(r[1]) for r in rows if r[0] == "click")
    return frames, presented, click


def ncc(a, b):
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-9))


def finish_ms(run, app, stage):
    frames, presented, click = timer(run, stage)
    start = int(np.searchsorted(presented, click))
    if stage == "search":
        settled = frames[-1]
        diff = np.abs(frames - settled).mean(axis=(1, 2, 3))
        hit = next(i for i in range(start, len(frames)) if diff[i:].max() < 3)
    elif stage == "open":
        template = np.load(TEMPLATES)[app].astype(np.float32)
        hit = next(i for i in range(start, len(frames)) if ncc(frames[i], template) > 0.8)
    else:
        brightness = frames.mean(axis=(1, 2, 3))
        black = max(i for i in range(start, len(frames)) if brightness[i] < 1.5 and brightness[i:].min() < 200)
        hit = next(i for i in range(black, len(frames)) if brightness[i] >= 2.0)
    return (presented[hit] - click) / 1e6


def click_points(run, app):
    """Where the virtual pointer clicked, in screen pixels (1280x800)."""
    receipt = json.loads((run / "receipt.json").read_text())
    if app == "chromium":
        return {"search": (884, 28), "open": (receipt["target"]["x"], receipt["target"]["y"]),
                "switch": (receipt["switch_target"]["x"], receipt["switch_target"]["y"])}
    button = None
    for line in (run / "events.jsonl").read_text().splitlines():
        for target in (json.loads(line).get("state") or {}).get("targets", []):
            if target.get("kind") == "search_button":
                button = target["rect"]
        if button:
            break
    centre = lambda r: (r[0] + r[2] / 2, r[1] + r[3] / 2)
    x0, y0, w, h = receipt["switch_target"]["rect"]
    return {"search": centre(button), "open": centre(receipt["target"]["rect"]),
            "switch": (x0 + min(150, w / 2), y0 + h / 2)}


def measure(run, app):
    epoch0, mono0 = (int(x) for x in (run / "clock-pair").read_text().split())
    receipt = json.loads((run / "receipt.json").read_text())
    anchors = {"scroll": (receipt["scroll"]["start_epoch_ms"] * 1e6 - epoch0) / 1e9}
    for stage in ("search", "open", "switch"):
        anchors[stage] = (timer(run, stage)[2] - mono0) / 1e9
    return {"anchor_s": anchors, "cores": receipt["scroll"]["cpu_cores"],
            "finish_ms": {s: finish_ms(run, app, s) for s in ("search", "open", "switch")},
            "clicks": click_points(run, app)}


# ---- overlay (ASS, rendered by libass) --------------------------------------------------------

def ass_colour(rgb, alpha=0):
    r, g, b = rgb
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}&"


def ts(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def rounded(w, h, r):
    return (f"m {r} 0 l {w - r} 0 b {w} 0 {w} 0 {w} {r} l {w} {h - r} b {w} {h} {w} {h} {w - r} {h} "
            f"l {r} {h} b 0 {h} 0 {h} 0 {h - r} l 0 {r} b 0 0 0 0 {r} 0")


def circle(r):
    k = r * 0.5523
    return (f"m 0 {-r} b {k} {-r} {r} {-k} {r} 0 b {r} {k} {k} {r} 0 {r} "
            f"b {-k} {r} {-r} {k} {-r} 0 b {-r} {-k} {-k} {-r} 0 {-r}")


class Overlay:
    """Times passed in are real seconds; `slow` stretches them onto the slowed-down clip."""

    def __init__(self, slow=1):
        self.lines = []
        self.slow = slow

    def add(self, layer, start, end, text):
        k = self.slow
        text = re.sub(r"\\t\((\d+),(\d+),", lambda m: f"\\t({int(m[1]) * k},{int(m[2]) * k},", text)
        self.lines.append(f"Dialogue: {layer},{ts(start * k)},{ts(end * k)},Base,,0,0,0,,{text}")

    def box(self, x, y, w, h, start, end, fill, alpha=0x40, layer=1, border=None):
        bord = f"\\bord3\\3c{ass_colour(border)}" if border else "\\bord0"
        self.add(layer, start, end, f"{{\\an7\\pos({x},{y})\\p1\\1c{ass_colour(fill)}\\1a&H{alpha:02X}&{bord}\\shad0}}"
                                    f"{rounded(w, h, 12)}")

    def text(self, x, y, s, start, end, size, rgb, an=7, bold=True, layer=3):
        self.add(layer, start, end, f"{{\\an{an}\\pos({x},{y})\\fs{size}\\b{int(bold)}\\1c{ass_colour(rgb)}\\bord0\\shad0}}{s}")

    def write(self, path):
        path.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1320\nWrapStyle: 2\n\n"
                        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
                        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
                        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                        "Style: Base,Google Sans,34,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1\n\n"
                        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                        + "\n".join(self.lines) + "\n")


def stage_overlay(stage, label, length, runs, number):
    o = Overlay(SLOW[stage])
    done = {app: runs[app]["cores"] if stage == "scroll" else runs[app]["finish_ms"][stage] for app, _ in APPS}
    best = min(done, key=done.get)
    black, white = (0, 0, 0), (255, 255, 255)
    for i, (app, colour) in enumerate(APPS):
        qx, qy = (i % 2) * QW, (i // 2) * QH
        # name tag with a colour rail, and the stage label
        o.box(qx + 18, qy + 16, 210, 64, 0, length, black, 0x38)
        o.text(qx + 36, qy + 20, NAME[app], 0, length, 38, white)
        o.add(3, 0, length, f"{{\\an7\\pos({qx + 36},{qy + 66})\\p1\\1c{ass_colour(colour)}\\bord0\\shad0}}m 0 0 l 120 0 l 120 5 l 0 5")
        bx, by, bw, bh = qx + QW - 318, qy + 16, 300, 84
        if stage == "scroll":
            o.box(bx, by, bw, bh, 0, length, colour, 0x00, border=MINT if app == best else None)
            o.text(bx + bw - 22, by + 14, f"{done[app]:.2f} cores", 0, length, 52, black, an=9)
            if app == best:
                o.box(bx + bw - 210, by + bh + 10, 210, 46, 0, length, MINT, 0x00)
                o.text(bx + bw - 105, by + bh + 14, "LEAST CPU", 0, length, 30, black, an=8)
            # the input: 15 notches down at 100 ms each, then 12 up
            o.box(qx + 18, qy + QH - 76, 260, 58, BEFORE, length, black, 0x30)
            o.text(qx + 38, qy + QH - 68, "wheel ↓ 15", BEFORE, BEFORE + 1.5, 36, MINT)
            o.text(qx + 38, qy + QH - 68, "wheel ↑ 12", BEFORE + 1.5, length, 36, MINT)
            continue
        frozen = BEFORE + done[app] / 1000
        o.box(bx, by, bw, bh, 0, frozen, black, 0x30)
        o.text(bx + bw - 22, by + 6, "0 ms", 0, BEFORE, 62, colour, an=9)
        t, step = 0.0, 1 / (30 * SLOW[stage])
        while BEFORE + t < frozen:
            o.text(bx + bw - 22, by + 6, f"{t * 1000:,.0f} ms", BEFORE + t, min(frozen, BEFORE + t + step), 62, colour, an=9)
            t += step
        o.box(bx, by, bw, bh, frozen, length, colour, 0x00, border=MINT if app == best else None)
        o.text(bx + bw - 22, by + 6, f"{done[app]:,.0f} ms", frozen, length, 62, black, an=9)
        if app == best:
            o.box(bx + bw - 190, by + bh + 10, 190, 46, frozen, length, MINT, 0x00)
            o.text(bx + bw - 95, by + bh + 14, "FASTEST", frozen, length, 30, black, an=8)
        # the input: a ripple where the pointer clicked
        cx, cy = runs[app]["clicks"][stage]
        x, y = qx + cx * SCALE, qy + cy * SCALE
        o.add(5, BEFORE, BEFORE + 0.6, f"{{\\an7\\pos({x:.0f},{y:.0f})\\p1\\1a&HFF&\\bord5\\3c{ass_colour(MINT)}\\shad0"
                                       f"\\fscx30\\fscy30\\t(0,600,\\fscx150\\fscy150\\3a&HFF&)}}{circle(34)}")
        o.add(5, BEFORE, BEFORE + 0.4, f"{{\\an7\\pos({x:.0f},{y:.0f})\\p1\\1c{ass_colour(MINT)}\\bord0\\shad0"
                                       f"\\t(0,400,\\1a&HFF&)}}{circle(10)}")
    title = dict((s[0], s[1]) for s in STAGES)[stage]
    o.text(W // 2, GRID + 18, f"{number} / {len(STAGES)} · {title}", 0, length, 44, white, an=8, layer=7)
    speed = {2: "½", 3: "⅓"}.get(SLOW[stage], f"1/{SLOW[stage]}")
    o.text(W // 2, GRID + 72, f"{label} · slowed to {speed} speed, counters in real time", 0, length, 32,
           (170, 170, 170), an=8, layer=7)
    return o


# ---- encoding ---------------------------------------------------------------------------------

def stage_clip(runs, number, stage, label, after, tmp):
    length = BEFORE + after
    inputs, filters = [], []
    for i, (app, _) in enumerate(APPS):
        start = max(0.0, runs[app]["anchor_s"][stage] - BEFORE)
        inputs += ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(runs[app]["dir"] / "screen.mkv")]
        filters.append(f"[{i}:v]setpts={SLOW[stage]}*(PTS-STARTPTS),fps=60,scale={QW}:{QH}:flags=lanczos[q{i}]")
    overlay = stage_overlay(stage, label, length, runs, number)
    ass = tmp / f"{stage}.ass"
    overlay.write(ass)
    filters.append("[q0][q1][q2][q3]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[g]")
    filters.append(f"[g]pad={W}:{H}:0:0:black,ass={ass}:fontsdir={FONT}[out]")
    path = tmp / f"{stage}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(filters), "-map", "[out]",
                    "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "60",
                    "-t", f"{length * SLOW[stage]:.3f}", str(path)], check=True)
    return path


def font(px, weight="Regular"):
    return ImageFont.truetype(str(FONT / f"GoogleSans-{weight}.ttf"), px)


def still(path_png, seconds, tmp, name):
    path = tmp / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", f"{seconds}", "-i", str(path_png),
                    "-vf", "fps=60,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "18", str(path)],
                   check=True)
    return path


def intro(tmp):
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((140, 420), "iced · GPUI · Rune · Chromium", font=font(40, "Medium"), fill=(150, 150, 150))
    d.text((140, 480), "Same clicks, four apps", font=font(110, "Bold"), fill=(255, 255, 255))
    for k, (_, colour) in enumerate(APPS):
        d.rounded_rectangle((140 + k * 190, 650, 300 + k * 190, 660), 5, fill=colour)
    d.text((140, 720), "Live YouTube · one filmed take · the counter stops when each app is done",
           font=font(36), fill=(170, 170, 170))
    png = tmp / "intro.png"
    im.save(png)
    return still(png, 2.0, tmp, "intro")


def outro(runs, tmp):
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((120, 110), "Same clicks, four apps", font=font(72, "Bold"), fill=(255, 255, 255))
    d.text((120, 205), "This filmed take on live YouTube · best in mint · the repeated medians are in the next image",
           font=font(32), fill=(160, 160, 160))
    cols = [(app, colour) for app, colour in APPS]
    x0, xs, y = 120, [720, 1020, 1320, 1620], 330
    for (app, colour), x in zip(cols, xs, strict=True):
        d.text((x + 200, y), NAME[app], font=font(44, "Bold"), fill=colour, anchor="ra")
    rows = [("Scroll CPU", "27 wheel notches", lambda a: runs[a]["cores"], "{:.2f} cores")]
    short = {"search": "Search", "open": "First video", "switch": "Second video"}
    detail = {"search": "Click → results drawn", "open": "Click → first picture",
              "switch": "Back, then click → first picture"}
    rows += [(short[s], detail[s], (lambda s: lambda a: runs[a]["finish_ms"][s])(s), "{:,.0f} ms")
             for s, *_ in STAGES[1:]]
    for k, (title, detail, value, fmt) in enumerate(rows):
        yy = y + 110 + k * 170
        d.rounded_rectangle((x0 - 20, yy - 20, W - 100, yy + 120), 18, fill=(16, 16, 16))
        d.text((x0, yy), title, font=font(46, "Bold"), fill=(255, 255, 255))
        d.text((x0, yy + 62), detail, font=font(28), fill=(150, 150, 150))
        vals = {a: value(a) for a, _ in cols}
        best = min(vals, key=vals.get)
        for (app, _), x in zip(cols, xs, strict=True):
            d.text((x + 200, yy + 10), fmt.format(vals[app]), font=font(50, "Bold"),
                   fill=MINT if app == best else (230, 230, 230), anchor="ra")
    d.text((120, H - 100), "One take each, so expect run-to-run noise. Native apps prewarm the player; Chromium is the "
                           "YouTube web app.", font=font(28), fill=(140, 140, 140))
    png = tmp / "outro.png"
    im.save(png)
    return still(png, 4.5, tmp, "outro")


def main():
    rec, out = Path(sys.argv[1]), Path(sys.argv[2])
    runs = {}
    for app, _ in APPS:
        run = next(p for p in sorted(rec.glob(f"*-{app}")) if (p / "screen.mkv").is_file())
        runs[app] = measure(run, app) | {"dir": run}
        print(app, {k: round(v) for k, v in runs[app]["finish_ms"].items()}, f"{runs[app]['cores']:.2f} cores")
    if "--receipts" in sys.argv:
        path = Path(sys.argv[sys.argv.index("--receipts") + 1])
        path.write_text(json.dumps({"method": __doc__.split("Usage:")[0].strip(), "recording": str(rec.relative_to(ROOT)),
                                    "clients": {a: {k: v for k, v in r.items() if k != "dir"} | {"source": str((r["dir"] / "screen.mkv").relative_to(ROOT))}
                                                for a, r in runs.items()}}, indent=1, default=float) + "\n")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        parts = [intro(tmp)]
        parts += [stage_clip(runs, n, stage, label, after, tmp) for n, (stage, _, label, after) in enumerate(STAGES, 1)]
        parts.append(outro(runs, tmp))
        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        "-movflags", "+faststart", str(out)], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
