#!/usr/bin/env python3
"""Compose the four-way walkthrough reel from tools/iso-test/four-way recordings.

Layout: a 2x2 grid with iced, GPUI and Rune, and Chromium in the bottom right. The four
recordings are cut into the same four stages (scroll, search, open a video, go back and open a
second video), and every stage starts on the same instant in all four quadrants: the
scroll's first wheel notch, or the click that starts the stage. Each quadrant then plays in
real time with a counter showing time since that click, so you can see who gets there first.
An end card shows the measured medians from docs/media/article-numbers.json.

Anchors come from the recording itself:
- clock-pair: wall and monotonic clocks read together just before the recorder started;
- receipt.json scroll.start_epoch_ms (wall clock);
- search.csv / open.csv / switch.csv: the click timer's first frame (monotonic clock).
The recorder's start-up lag is the same constant for every client, so it shifts all four
quadrants equally and the stages stay in sync.

Usage: python tools/viz/four_way_reel.py RECORDING_DIR OUT.mp4
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONT = ROOT / "assets/fonts"
APPS = (("iced", (79, 209, 255)), ("gpui", (255, 181, 71)), ("rune", (185, 140, 255)), ("chromium", (157, 202, 255)))
NAME = {"iced": "iced", "gpui": "GPUI", "rune": "Rune", "chromium": "Chromium · live YouTube"}
STAGES = (("scroll", "Scroll the results", 0.3, 3.2), ("search", "Search", 0.3, 2.2),
          ("open", "Open a video", 0.3, 2.6), ("switch", "Back, then open a second video", 0.3, 2.6))
W, H = 1920, 1200          # output; each quadrant 960x600
QW, QH = 960, 600


def anchors(run):
    epoch0, mono0 = (int(x) for x in (run / "clock-pair").read_text().split())
    receipt = json.loads((run / "receipt.json").read_text())
    out = {"scroll": (receipt["scroll"]["start_epoch_ms"] * 1e6 - epoch0) / 1e9}
    for stage in ("search", "open", "switch"):
        first = (run / f"{stage}.csv").read_text().splitlines()[0].split(",")
        out[stage] = (int(first[2]) - mono0) / 1e9
    return out


def hexes(rgb):
    return "0x%02x%02x%02x" % rgb


def stage_grid(runs, stage, title, before, after, tmp):
    """One synced 2x2 clip for a stage."""
    inputs, filters = [], []
    for i, (app, color) in enumerate(APPS):
        start = max(0.0, runs[app]["anchors"][stage] - before)
        inputs += ["-ss", f"{start:.3f}", "-t", f"{before + after:.3f}", "-i", str(runs[app]["dir"] / "screen.mkv")]
        bold = FONT / "GoogleSans-Bold.ttf"
        counter = f"%{{eif\\:max(0\\,(t-{before})*1000)\\:d}} ms"
        filters.append(
            f"[{i}:v]setpts=PTS-STARTPTS,fps=60,scale={QW}:{QH}:flags=lanczos,"
            f"drawbox=x=0:y=0:w={QW}:h=52:color=black@0.72:t=fill,"
            f"drawtext=fontfile='{bold}':text='{NAME[app]}':fontcolor={hexes(color)}:fontsize=30:x=18:y=11,"
            f"drawtext=fontfile='{bold}':text='{counter}':fontcolor=white:fontsize=30:x=w-tw-18:y=11[q{i}]")
    filters.append("[q0][q1][q2][q3]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[g]")
    filters.append(f"[g]drawbox=x=0:y={H - 64}:w={W}:h=64:color=black@0.8:t=fill,"
                   f"drawtext=fontfile='{FONT / 'GoogleSans-Bold.ttf'}':text='{title}':fontcolor=white:fontsize=34:"
                   f"x=(w-tw)/2:y=h-50[out]")
    path = tmp / f"{stage}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(filters), "-map", "[out]",
                    "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "60", str(path)],
                   check=True)
    return path


def end_card(tmp):
    numbers = json.loads((ROOT / "docs/media/article-numbers.json").read_text())
    real, ref = numbers["real_screen"], numbers["chromium_reference"]
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    f = lambda px, w="Regular": ImageFont.truetype(str(FONT / f"GoogleSans-{w}.ttf"), px)
    d.text((120, 120), "Click to first frame", font=f(72, "Bold"), fill=(255, 255, 255))
    d.text((120, 215), "Median of ten launches on the laptop's 165 Hz screen · lower is better", font=f(34), fill=(170, 170, 170))
    rows = [(app, real["first_frame_ms"][app]["median"], "720p clip, player prepared") for app in ("iced", "gpui", "rune")]
    rows.append(("chromium", ref["first_frame_ms"]["median"], "live stream over the network"))
    top = max(r[1] for r in rows)
    for k, (app, ms, note) in enumerate(rows):
        y = 360 + k * 170
        color = dict(APPS)[app]
        d.text((120, y), NAME[app].split(" ·")[0], font=f(48, "Bold"), fill=color)
        d.rounded_rectangle((520, y + 8, 520 + int(1100 * ms / top), y + 62), 12, fill=color)
        d.text((540 + int(1100 * ms / top), y + 6), f"~{ms:,.0f} ms", font=f(44, "Bold"), fill=(255, 255, 255))
        d.text((520, y + 76), note, font=f(28), fill=(150, 150, 150))
    d.text((120, H - 110), "The Rust apps replay one saved feed; Chromium loads live YouTube, so it's a reference.", font=f(30), fill=(150, 150, 150))
    png = tmp / "end.png"
    im.save(png)
    path = tmp / "end.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", "4", "-i", str(png), "-vf", "fps=60,format=yuv420p",
                    "-c:v", "libx264", "-preset", "slow", "-crf", "18", str(path)], check=True)
    return path


def main():
    rec, out = Path(sys.argv[1]), Path(sys.argv[2])
    runs = {}
    for app, _ in APPS:
        run = next(p for p in sorted(rec.glob(f"*-{app}")) if (p / "screen.mkv").is_file())
        runs[app] = {"dir": run, "anchors": anchors(run)}
        print(app, {k: round(v, 2) for k, v in runs[app]["anchors"].items()})
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        parts = [stage_grid(runs, *s, tmp) for s in STAGES] + [end_card(tmp)]
        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        "-movflags", "+faststart", str(out)], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
