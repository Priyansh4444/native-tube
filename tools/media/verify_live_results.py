#!/usr/bin/env python3
"""Check live YouTube summaries and optionally regenerate the X graphic."""
import argparse
import json
from math import isclose
from pathlib import Path
from statistics import mean, median
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "docs/media/live-ten-results.json"
SAMPLE_LIMIT = 10
CLIENTS = (
    ("iced", "iced-1", (79, 209, 255)),
    ("GPUI", "gpui-1", (255, 181, 71)),
    ("Rune", "rune-1", (185, 140, 255)),
    ("Chromium", "chromium-auto", (157, 202, 255)),
)
METRICS = (
    ("CPU cycles (billions)", "Processor clock ticks spent running the app.",
     "journey_cycles", 1e9, 2, True),
    ("Retired instructions (billions)", "CPU instructions that completed and took effect.",
     "journey_instructions", 1e9, 2, True),
    ("Peak proportional RAM (MiB)", "Peak RAM with shared pages split among processes.",
     "journey_pss_peak_mib", 1, 0, True),
    ("Peak shared GPU memory (MiB)", "Peak resident system RAM tracked for the Intel GPU.",
     "journey_gpu_resident_mib", 1, 0, True),
    ("GPU render engine active (%)", "Share of the run spent on graphics work.",
     "journey_gpu_render_pct", 1, 2, False),
    ("GPU video engines active (%)", "Video engine work as a share of the run.",
     "journey_gpu_video_pct", 1, 2, False),
)


def verify_receipt(trial, receipt):
    expected = "aqz-KE-bpKQ"
    second_expected = "YE7VzlLtp-4"
    if trial["client"] == "chromium":
        query = parse_qs(urlparse(receipt["refined_result_url"]).query)
        if query.get("search_query") != ["blender big buck bunny official"]:
            raise ValueError("Unexpected Chromium search query")
        first, first_id = receipt["page"], "playerId"
        second = receipt.get("switch_observation")
    else:
        if receipt["prefetch"] != (trial["mode"] == "1") or receipt["prewarm"] != "full":
            raise ValueError("Unexpected native prefetch or prewarm policy")
        first, first_id = receipt["watch_state"]["video"], "id"
        second = receipt.get("switch_playback")

    if first[first_id] != expected or first["position"] <= .05:
        raise ValueError("First upload did not advance")
    if trial["status"] == "complete":
        if not second or second["id"] != second_expected or second["position"] <= .05:
            raise ValueError("Second upload did not advance")


def verify(data, receipts):
    metrics_checked = 0
    receipts_checked = 0
    for name, summary in data["summary"].items():
        client, mode = name.split("-")
        trials = [t for t in data["trials"] if t["client"] == client and
                  t["mode"] == mode and t["power"] == "AC"]
        valid = [t for t in trials if t["status"] in ("observed", "complete")]
        for metric, reported in summary["stats"].items():
            values = [
                t["metrics"][metric] for t in valid if metric in t["metrics"]
                and (not metric.startswith("journey_") or t["status"] == "complete")
            ]
            samples = values[:SAMPLE_LIMIT]
            if (not samples or reported["n"] != len(samples) or
                    reported["eligible"] != len(values) or
                    not isclose(reported["mean"], mean(samples)) or
                    not isclose(reported["median"], median(samples)) or
                    not isclose(reported["min"], min(samples)) or
                    not isclose(reported["max"], max(samples))):
                raise ValueError(f"Summary disagrees with AC samples: {name} / {metric}")
            metrics_checked += 1
        if receipts is not None:
            for trial in valid:
                path = receipts / trial["receipt_dir"] / "receipt.json"
                try:
                    verify_receipt(trial, json.loads(path.read_text()))
                except (OSError, ValueError, KeyError) as exc:
                    raise ValueError(f"{path}: {exc}") from exc
                receipts_checked += 1
    return metrics_checked, receipts_checked


def render_card(data, output):
    from resource_card import MINT, MUTED, render_table

    columns = [("Whole-run median · lower is better", 620, MUTED, "left")]
    columns += [(label, 205, color, "right") for label, _, color in CLIENTS]
    rows = []
    for label, note, metric, unit, precision, rank in METRICS[:4]:
        precision = min(precision, 1)
        samples = [data["summary"][condition]["stats"][metric] for _, condition, _ in CLIENTS]
        if any(sample["n"] != SAMPLE_LIMIT for sample in samples):
            raise ValueError(f"Card requires {SAMPLE_LIMIT} valid samples for {label}")
        values = [round(sample["median"] / unit, precision) for sample in samples]
        winners = {i for i, value in enumerate(values) if rank and value == min(values)}
        cells = [(f"~{value:,.{precision}f}", None, MINT if i in winners else None, i in winners)
                 for i, value in enumerate(values)]
        rows.append([(label, note, None, True), *cells])

    render_table(output, "What a live YouTube run costs",
                 "Intel integrated GPU · 10 valid samples per client · launch through second play",
                 columns, rows,
                 footer="Mint marks lowest median. Native hover prefetch on. GPU RAM can overlap proportional RAM.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipts", type=Path, help="Optional directory containing original run receipts")
    parser.add_argument("--output", type=Path, help="Render the verified medians as a PNG (requires Pillow)")
    args = parser.parse_args()
    data = json.loads(SOURCE.read_text())
    metrics, receipts = verify(data, args.receipts)
    print(f"Verified {metrics} summary rows against recorded per-run values.")
    if args.receipts:
        print(f"Checked exact upload IDs and advancing playback in {receipts} original receipts.")
    if args.output:
        render_card(data, args.output)
        print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
