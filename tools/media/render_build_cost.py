#!/usr/bin/env python3
"""Recalculate first-delivery agent costs from the T3 Code usage export."""

import argparse
import json
from pathlib import Path

from resource_card import MUTED, render_table
from verify_live_results import CLIENTS, ROOT


SOURCE = ROOT / "docs/media/t3-first-build-usage.json"
OUTPUT = ROOT / "docs/media/charts/first-build-cost.png"


def totals(build, rates):
    turns = build["turns"]
    input_tokens = sum(turn["inputTokens"] for turn in turns)
    cached = sum(turn["cachedInputTokens"] for turn in turns)
    written = sum(turn["cacheCreationTokens"] for turn in turns)
    output_tokens = sum(turn["outputTokens"] for turn in turns)
    uncached = input_tokens - cached - written
    cost = sum(value * rates[key] for key, value in (
        ("uncached_input", uncached), ("cached_input", cached),
        ("cache_creation", written), ("output", output_tokens),
    )) / 1e6
    return {
        "input tokens": input_tokens,
        "output tokens": output_tokens,
        "usage cost": cost,
    }


def millions(value):
    return f"~{value / 1e6:.0f}M"


def thousands(value):
    rounded = round(value / 1e4) * 10
    return f"~{rounded:.0f}k"


def draw(output):
    data = json.loads(SOURCE.read_text())
    rates = data["dollars_per_million"]
    records = [totals(data["builds"][app], rates) for app, _, _ in CLIENTS[:3]]
    short_write = [totals(data["builds"][app], {**rates, "cache_creation": 5})
                   for app, _, _ in CLIENTS[:3]]
    columns = [("Metric", 530, MUTED, "left")]
    columns += [(app, 310, color, "right") for app, _, color in CLIENTS[:3]]
    rows = [
        ["Input tokens (mostly cache reads)", *(millions(record["input tokens"]) for record in records)],
        ["Output tokens", *(thousands(record["output tokens"]) for record in records)],
        ["API list-rate estimate", *(f"~${low['usage cost']:.0f}–${high['usage cost']:.0f}"
                                    for low, high in zip(short_write, records, strict=True))],
    ]
    render_table(output, "What the delegated frontend builds cost",
                 "First deliveries · Opus API rates · shared work counted separately",
                 columns, rows,
                 footer="Range uses 5-minute or 1-hour cache writes. Shared work, coordination and follow-ups are outside these columns.")


def draw_sizes(output):
    # NOW checkpoint from .cache/media/out/final/metrics.json and the audited line counts.
    # Column order matches the other comparison charts: iced, GPUI, Rune.
    columns = [("Metric", 530, MUTED, "left")]
    columns += [(app, 310, color, "right") for app, _, color in CLIENTS[:3]]
    rows = [
        ["Stripped release binary", "29.6 MiB", "52.7 MiB", "42.2 MiB"],
        ["App source lines now", "13,518", "12,653", "10,631"],
        ["App source lines at first delivery", "3,762", "3,045", "2,508"],
    ]
    render_table(output, "Build footprint",
                 "NOW checkpoint. Stripped binaries and app source lines.",
                 columns, rows,
                 footer="The shared ntctl binary was 11.0 MiB.")


def draw_bugs(output):
    # Incident catalog in tools/media/hiccups.py, same split the article already cites.
    columns = [("Metric", 530, MUTED, "left")]
    columns += [(app, 310, color, "right") for app, _, color in CLIENTS[:3]]
    rows = [
        ["Recorded framework incidents", "7", "6", "7"],
        ["Written up under docs/upstream", "3", "3", "1"],
    ]
    render_table(output, "Bugs by framework",
                 "Frontend incidents only. Core had 14. Tooling and orchestration had 9.",
                 columns, rows,
                 footer="Catalog counts, not a ranking. One incident can be a miss, a crash, or a perf regression.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--bugs", type=Path, default=ROOT / "docs/media/charts/framework-bugs.png")
    parser.add_argument("--sizes", type=Path, default=ROOT / "docs/media/charts/framework-sizes.png")
    args = parser.parse_args()
    draw(args.output)
    draw_bugs(args.bugs)
    draw_sizes(args.sizes)
