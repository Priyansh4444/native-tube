#!/usr/bin/env python3
"""Render the real-screen comparison card (docs/media/charts/real-screen.png) in the article's
original table style, from docs/media/article-numbers.json. Native cells show the median and
min-max of ten runs; mint marks the best median or a tie. Chromium is a live-YouTube reference,
never highlighted, and each of its cells names where it was measured."""

import json

from resource_card import MINT, MUTED, render_table
from verify_live_results import CLIENTS, ROOT

ROWS = (
    # key, label, detail, unit, digits
    ("window_ms", "Window appears", "Launch → window on screen", "ms", 0),
    ("home_ms", "Home ready", "Launch → Home drawn", "ms", 0),
    ("first_frame_ms", "Click to first frame", "720p clip · player prepared", "ms", 0),
    ("switch_ms", "Switch video", "Next video → its first frame", "ms", 0),
    ("home_idle_mib", "Home idle memory", "Real RAM used (PSS)", "MiB", 0),
    ("peak_mib", "Playback peak memory", "Home, play and switch", "MiB", 0),
    ("scroll_fps", "Scroll frame rate", "27 wheel notches · higher is better", "fps", 0),
    ("scroll_cpu_ms_per_frame", "Scroll CPU per frame", "CPU time per drawn frame", "ms", 1),
)
PLAYER = (
    ("playback_cores", "Video CPU, own video layer", "720p clip · shipped path", "cores", 2),
    ("software_playback_cores", "Video CPU, via the app", "Same clip · copied through RAM", "cores", 2),
    ("first_frame_prewarm_off_ms", "First frame, cold player", "Player not prepared on Home", "ms", 0),
    ("home_idle_prewarm_off_mib", "Home idle memory, no player", "Player not prepared · PSS", "MiB", 0),
)


def main():
    numbers = json.loads((ROOT / "docs/media/article-numbers.json").read_text())
    real, browser = numbers["real_screen"], numbers["chromium_reference"]
    columns = [
        ("Benchmark · lower is better", 330, MUTED, "left"),
        *((label, 205, client[2], "right") for label, client in
          zip(("iced", "GPUI", "Rune"), CLIENTS[:3], strict=True)),
        ("Chromium · live reference", 360, CLIENTS[3][2], "right"),
    ]
    rows = []
    for section, table in ((None, ROWS), ("Player", PLAYER)):
        if section:
            rows.append([(section, "", MUTED, True), "", "", "", ""])
        for key, label, detail, unit, digits in table:
            row = [(label, detail, None, True)]
            for app in ("iced", "gpui", "rune"):
                cell = real[key][app]
                row.append((f"~{cell['median']:,.{digits}f} {unit}", f"{cell['min']:,.{digits}f}–{cell['max']:,.{digits}f}",
                            MINT if cell["best"] else None, cell["best"]))
            ref = browser.get(key)
            if ref:
                spread = f" · {ref['min']:,.{digits}f}–{ref['max']:,.{digits}f}" if "min" in ref else ""
                row.append((f"~{ref['median']:,.{digits}f} {unit}", f"{ref['source']}{spread}", None, False))
            else:
                row.append(("not isolated", "live page mixes in", MUTED, False))
            rows.append(row)
    foot = json.loads((ROOT / "docs/media/footprint.json").read_text())
    rows.append([("Project footprint", "", MUTED, True), "", "", "", ""])
    for label, detail, key, fmt in (("Release binary", "Stripped, as benchmarked", "stripped_mib", "{:.0f} MiB"),
                                    ("App Rust source", "Lines, shared core not included", "app_rust_lines", "{:,} lines"),
                                    ("Dependencies", "Packages in Cargo.lock", "cargo_lock_packages", "{:,}")):
        vals = foot[key]
        low = min(vals.values())
        rows.append([(label, detail, None, True),
                     *((fmt.format(round(vals[a]) if key == "stripped_mib" else vals[a]), None,
                        MINT if vals[a] == low else None, vals[a] == low) for a in ("iced", "gpui", "rune")),
                     ("n/a", "not comparable", MUTED, False)])
    n = real["window_ms"]["iced"]["n"]
    render_table(ROOT / "docs/media/charts/real-screen.png", "On the real laptop screen",
                 f"165 Hz panel · Intel GPU · same saved feed and clip for the Rust apps · median of {n} runs",
                 columns, rows,
                 footer="Mint = best native median, or a median inside the best app's range. Grey = min–max. "
                        "Chromium loads live YouTube, so it's a reference, not a contestant.")


if __name__ == "__main__":
    main()
