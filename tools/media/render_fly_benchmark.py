#!/usr/bin/env python3
"""Render the saved Fly VM trials as the article's benchmark graphic."""

import argparse
import json
from pathlib import Path
from statistics import mean, median

from resource_card import MINT, MUTED, render_table
from verify_live_results import CLIENTS, ROOT


SOURCE = ROOT / "docs/media/fly-chart-trials.json"
OUTPUT = ROOT / "docs/media/charts/fly-benchmark.png"
ROWS = (
    ("window_ms", "Window appears", "From launch", "ms", 0, "iced led at window map", "iced"),
    ("home_ms", "Home feed ready", "From launch · saved feed", "ms", 0, "Rune filled Home faster after map", "iced"),
    ("open_ms", "Click to first frame", "Local 720p · player prewarmed", "ms", 0, "iced led with a warm player", "iced"),
    ("home_idle_pss_mib", "Home idle memory", "PSS · player prewarmed", "MiB", 0, "iced had the lowest idle RAM", "iced"),
    ("peak_pss_mib", "Playback peak memory", "PSS · Home, play and switch", "MiB", 0, "Rune had the lowest peak RAM", "rune"),
    ("wheel_fps", "Scroll frame rate", "27 wheel notches", "fps", 1, "iced held about 60 fps", "iced"),
    ("wheel_p95_ms", "Scroll frame interval", "p95 · lower is better", "ms", 1, "iced had the shortest interval", "iced"),
    ("wheel_cores", "Scroll CPU", "27 wheel notches", "cores", 2, "iced used the least CPU", "iced"),
    ("wheel_instructions_per_frame", "Scroll CPU instructions", "Millions per drawn frame", "M", 0,
     "iced did the least work per frame", "iced"),
    ("playback_cores", "Local playback CPU", "Local 720p · player prewarmed", "cores", 2, "Same CPU use at this precision", "iced"),
)


def draw(output):
    trials = json.loads(SOURCE.read_text())["clients"]
    names = ("iced", "gpui", "rune")
    labels = ("iced 0.14", "GPUI", "Rune")
    colors = {name: client[2] for name, client in zip(names, CLIENTS[:3], strict=True)}
    columns = [
        ("Metric", 335, MUTED, "left"),
        *((label, 220, colors[name], "right") for label, name in zip(labels, names, strict=True)),
        ("What stood out", 435, MINT, "left"),
    ]
    cells = []
    for key, label, detail, unit, precision, finding, winner in ROWS:
        row = [(label, detail, None, True)]
        factor = 1e6 if key == "wheel_instructions_per_frame" else 1
        leader = round(median(trial[key] / factor for trial in trials[winner]), precision)
        for name in names:
            values = [trial[key] / factor for trial in trials[name]]
            main = f"{median(values):.{precision}f} {unit}"
            note = f"avg {mean(values):.{precision}f} · {min(values):.{precision}f}–{max(values):.{precision}f}"
            highlighted = round(median(values), precision) == leader
            row.append((main, note, MINT if highlighted else None, highlighted))
        cells.append([*row, (finding, None, MINT, False)])
    render_table(output, "CPU-only Fly benchmark",
                 "4-vCPU VM with no GPU · five warm runs per native app · saved feed and local clip",
                 columns, cells,
                 footer="Values show median, average and observed range. Playback prewarmed. Scroll tested with prewarm off.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    draw(parser.parse_args().output)
