#!/usr/bin/env python3
"""Turn a fair.py `startup:full` run into a condition in docs/media/startup-clock-runs.json,
the data behind the startup Gantt.

  NT_FIXTURE_DELAY_MS=96 NT_ISO_BIN_ICED=... NT_ISO_BIN_GPUI=... NT_ISO_BIN_RUNE=... \\
      tools/iso-test/run.sh fair --slots startup:full --rounds 6 --label startup-clock-intel-delay96
  python tools/media/startup_clock.py .cache/iso-test/out/<that run> [--replace]

--replace swaps out an existing condition with the same setup label; otherwise it's appended.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/media/startup-clock-runs.json"


def condition(run):
    setup = json.loads((run / "setup.json").read_text())
    samples = {}
    for f in sorted(run.glob("startup/*/*/round-*/sample.json")):
        s = json.loads(f.read_text())
        samples.setdefault(s["app"], []).append({
            "round": s["round"], "launch_ms": s["startup_from_launch_ms"], "compositor_map_ms": s["window_ms"],
            "rust_marks_ms": s["startup_from_main_ms"], "rust_durations_ms": s.get("startup_duration_ms") or {},
            "application_order": s.get("order"), "host_load_1m": (s.get("gate") or {}).get("loadavg_1m_at_start")})
    for rows in samples.values():
        rows.sort(key=lambda r: r["round"])
    return {"receipt_directory": str(run.resolve().relative_to(ROOT)), "setup": setup, "samples": samples}


def main():
    run = Path(sys.argv[1])
    new = condition(run)
    data = json.loads(DATA.read_text())
    label = new["setup"]["label"]
    if "--replace" in sys.argv:
        data["conditions"] = [c for c in data["conditions"] if c["setup"]["label"] != label]
    data["conditions"].insert(0, new)
    DATA.write_text(json.dumps(data, indent=1))
    print(f"{label}: {', '.join(f'{a} {len(r)}' for a, r in new['samples'].items())} samples -> {DATA.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
