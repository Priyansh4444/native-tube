#!/usr/bin/env python3
"""Render the version-free "What we observed" summary table for the X article."""

from resource_card import MUTED, render_table
from verify_live_results import CLIENTS, ROOT


ROWS = (
    (
        "iced",
        ("Lowest Home idle memory and fewest scroll instructions per frame.",
         "12 mounted cards versus Rune’s 15"),
        ("Floating controls needed explicit message and focus wiring.",
         "Overlaying the search icon kept focus"),
    ),
    (
        "GPUI",
        ("Quick local video open and a short gap between scroll frames.",
         "Local 720p clip · player prewarm on"),
        ("The feed rebuilds on scroll and the client uses the most idle memory.",
         "Its fixed topic bar stays cached"),
    ),
    (
        "Rune",
        ("Fastest window and Home, with the lowest playback peak memory.",
         "Live values move rows already in the tree"),
        ("Wrapping live text triggered an assertion in this build.",
         "The workaround is a fixed box and a fade"),
    ),
)


def main():
    columns = [
        ("Framework", 300, MUTED, "left"),
        ("Benchmark observation", 590, MUTED, "left"),
        ("Implementation trade-off", 610, MUTED, "left"),
    ]
    rows = []
    for app, result, tradeoff in ROWS:
        color = next(color for name, _, color in CLIENTS if name == app)
        rows.append([(app, None, color, True), result, tradeoff])
    render_table(
        ROOT / "docs/media/charts/framework-observations.png",
        "What we observed",
        "Three NativeTube builds · Intel integrated-GPU laptop",
        columns,
        rows,
        footer="These observations describe the NativeTube builds on the test laptop.",
    )


if __name__ == "__main__":
    main()
