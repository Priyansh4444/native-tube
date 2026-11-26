"""Summarise a web-wheel run: presented frames from the traced pass, CPU and PSS from the
untraced pass. Round 0 is reported as the cold proxy; warm values are median (min-max) of
rounds 1-5, as in fair.md."""
import gzip
import json
import pathlib
import statistics
import sys

run = pathlib.Path(sys.argv[1])


def q(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, int(p * (len(s) - 1) + 0.5))]


def valid(sample):
    wheel = sample["wheel"]
    return (not sample["invalid"] and sample["visible"] == "visible" and len(wheel) == 27
            and all(w[4] and (w[2] > 0) == (n < 15) for n, w in enumerate(wheel))
            and sample["position"] == 360)


def frames(i):
    events = json.load(gzip.open(run / "trace" / f"trace-{i}.json.gz"))["traceEvents"]
    start = next(e["ts"] for e in events if e.get("name") == "nt-wheel-start")
    end = next(e["ts"] for e in events if e.get("name") == "nt-wheel-end")
    shown = sorted(e["ts"] for e in events
                   if e.get("name") == "Display::FrameDisplayed" and start <= e["ts"] <= end)
    gaps = [(b - a) / 1000 for a, b in zip(shown, shown[1:])]
    seconds = (end - start) / 1e6
    return {"fps": len(shown) / seconds, "frames": len(shown), "p95_ms": q(gaps, 0.95),
            "max_ms": max(gaps), "missed": sum(max(0, round(g / 16.667) - 1) for g in gaps)}


rows = {}
for pass_ in ("trace", "cpu"):
    samples = json.load(open(run / pass_ / "results.json"))["samples"]
    assert len(samples) == 6 and all(valid(s) for s in samples), f"{pass_}: validity gate"
    for i, s in enumerate(samples):
        p = s["process"]
        row = rows.setdefault(i, {})
        if pass_ == "trace":
            row.update(frames(i))
        else:
            row["cores"] = p["cpuTicks"] / p["clockTicksPerSecond"] / (p["wallMs"] / 1000)
            row["pss_mib"] = p["pssKiB"] / 1024

print("metric | warm median (min-max), rounds 1-5 | cold (round 0)")
for key, fmt in [("fps", ".1f"), ("p95_ms", ".1f"), ("max_ms", ".1f"), ("missed", ".0f"),
                 ("cores", ".2f"), ("pss_mib", ".0f")]:
    warm = [rows[i][key] for i in range(1, 6)]
    print(f"{key} | {statistics.median(warm):{fmt}} ({min(warm):{fmt}}-{max(warm):{fmt}}) | {rows[0][key]:{fmt}}")
