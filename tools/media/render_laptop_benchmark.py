#!/usr/bin/env python3
"""Render the updated native laptop benchmark in the article's compact style."""

import json
from statistics import median

from resource_card import MINT, MUTED, render_table
from verify_live_results import CLIENTS, ROOT


ROWS = (
    ("window_ms", "Window appears", "Launch → Sway window map", "ms", 0),
    ("home_ms", "Home ready", "Launch → Home visible", "ms", 0),
    ("open_ms", "Click to first frame", "720p clip · full prewarm", "ms", 0),
    ("home_idle_pss_mib", "Home idle memory", "PSS · full prewarm", "MiB", 0),
    ("peak_pss_mib", "Playback peak memory", "PSS · Home, play and switch", "MiB", 0),
    ("wheel_p95_ms", "Scroll frame interval", "p95 frame interval", "ms", 1),
    ("wheel_cores", "Scroll CPU", "27 wheel notches · prewarm off", "cores", 2),
    ("wheel_instructions_per_frame", "Scroll CPU instructions", "Millions per native draw · iced 12 cards / Rune 15", "M", 1),
)


def main():
    summary = json.loads((ROOT / "docs/media/local-ten-updated.json").read_text())["summary"]
    browser = json.loads((ROOT / "docs/media/laptop-chromium-reference.json").read_text())
    names = ("iced", "gpui", "rune")
    columns = [
        ("Benchmark · lower is better", 310, MUTED, "left"),
        *((label, 213, client[2], "right") for label, client in
          zip(("iced", "GPUI", "Rune"), CLIENTS[:3], strict=True)),
        ("Chromium · live reference", 371, CLIENTS[3][2], "right"),
    ]
    rows = []
    for key, label, detail, unit, digits in ROWS:
        row = [(label, detail, None, True)]
        scale = 1e6 if key == "wheel_instructions_per_frame" else 1
        native = [summary[app][key] for app in names]
        if any(sample["n"] != 10 for sample in native):
            raise ValueError(f"Expected ten samples per app for {key}")
        values = [round(sample["median"] / scale, digits) for sample in native]
        lowest = min(values)
        for value in values:
            row.append((f"~{value:,.{digits}f} {unit}", None,
                        MINT if value == lowest else None, value == lowest))
        reference = browser["metrics"][key]
        if "samples" in reference:
            samples = [value / scale for value in reference["samples"]]
            typical, low, high = median(samples), min(samples), max(samples)
        else:
            typical, low, high = reference["summary"]
        note = f"{reference['detail']} · {low:,.{digits}f}–{high:,.{digits}f}"
        row.append((f"~{typical:,.{digits}f} {unit}", note, None, False))
        rows.append(row)
    rows.extend([
        [("Project footprint & catalog", "", MUTED, True), "", "", "", ""],
        [("Frontend incidents", "Project catalog", None, True), "7", "6", "7", "—"],
        [("Stripped release binary", "Earlier build checkpoint", None, True),
         "29.6 MiB", "52.7 MiB", "42.2 MiB", "—"],
        [("App Rust source lines", "Earlier build checkpoint", None, True),
         "13,518", "12,653", "10,631", "—"],
    ])
    render_table(ROOT / "docs/media/charts/laptop-updated.png", "Laptop benchmark",
                 "Intel integrated GPU · native saved fixtures (10 runs each) · Chromium live YouTube (5 runs)",
                 columns, rows, footer="Mint marks lowest native median as shown. Chromium ranges are min–max from separate live workloads.")


if __name__ == "__main__":
    main()
