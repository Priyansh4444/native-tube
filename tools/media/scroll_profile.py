#!/usr/bin/env python3
"""Where each app spends CPU while scrolling: a flat perf profile of the 27-notch wheel window,
grouped into toolkit layers.

  NT_PERF_RECORD=wheel NT_ISO_BIN_ICED=... NT_ISO_BIN_GPUI=... NT_ISO_BIN_RUNE=... \\
      tools/iso-test/run.sh fair --slots wheel:full --rounds 3 --label profile-wheel
  python tools/media/scroll_profile.py .cache/iso-test/out/<that run> BIN_DIR [--top N]

The rig samples user-space on-CPU time (perf record -e task-clock:u, 3999 Hz) only inside the
wheel window. Call stacks need a lower perf_event_paranoid than the rig runs with, so this is
self time: the function that was running, not who called it. Round 1 (the cold proxy) is left
out. Writes docs/media/scroll-profile.json.
"""
import collections
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/media/scroll-profile.json"

# First matching rule wins. Each pattern is tested against "symbol (dso)".
# Threads first: the shared core's worker threads (thumbnail fetch and decode) are one layer, the
# same code in all three apps; everything else is attributed by symbol.
CORE_THREADS = ("nt-core",)
LAYERS = (
    ("GPU driver (Mesa)", r"\((/usr)?/lib/.*(vulkan_intel|iris|gallium|dri|libEGL|libGLX|libGL|libdrm|intel)"),
    ("Video player", r"\(.*(libmpv|libav|libsw|libplacebo|libass)"),
    ("Wayland and event loop", r"^(wayland_|calloop|smithay|winit|sctk|xkbcommon|mio|polling)|\(.*libwayland|\(.*libxkbcommon"),
    ("libc (copies, allocation)", r"^(malloc|free|realloc|calloc|cfree|_int_|__memmove|__memcpy|__memset|memcpy|memmove|memset|alloc::|__libc_|tcache|<alloc::|mi_|core::ptr::drop_in_place)|\(.*libc\.so.*\) *$"),
    ("Text (shaping, glyphs)", r"(cosmic_text|cryoglyph|glyphon|swash|rustybuzz|harfrust|ttf_parser|skrifa|font_types|read_fonts|fontdb|zeno|unicode_|yeslogic|parley|fontique|harfbuzz|text_system|TextSystem|LineLayout|shape_|glyph)"),
    ("Layout", r"(taffy|::layout|Layout\b|layout::|measure|flex)"),
    ("GPU API (wgpu)", r"(wgpu_core|wgpu_hal|wgpu::|wgpu_types|naga|ash::|gpu_alloc|gpu_descriptor|metal|blade)"),
    ("NativeTube code", r"^(nt_core|nt_iced|nt_gpui|nt_rune)|<nt_"),
)
APP_FRAMEWORK = {"iced": r"(iced|cryoglyph)", "gpui": r"(gpui|gpui_component)", "rune": r"(rune)"}


def clean(sym):
    s = sym.lstrip("<&*").removeprefix("dyn ").removeprefix("mut ")
    return s


def layer(app, comm, sym, dso):
    if comm in CORE_THREADS:
        return "Thumbnails (shared core)"
    key = f"{clean(sym)} ({dso})"
    for name, pattern in LAYERS:
        if re.search(pattern, key):
            return name
    if re.search(APP_FRAMEWORK[app], clean(sym).split("::")[0]):
        return "Toolkit (view, paint, scene)"
    if comm != f"nt-{app}":
        return "Other threads"
    return "Other UI-thread work"


def samples(data, symfs):
    text = subprocess.run(["perf", "script", "-i", str(data), "--symfs", str(symfs), "-F", "comm,period,ip,sym,dso"],
                          capture_output=True, text=True, check=True).stdout
    for line in text.splitlines():
        m = re.match(r"\s*(.+?)\s+(\d+)\s+[0-9a-f]+\s+(.*) \((.*)\)\s*$", line)
        if m:
            yield m.group(1), int(m.group(2)), m.group(3), m.group(4)


def main():
    run, bins = Path(sys.argv[1]), Path(sys.argv[2])
    top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else 12
    report = {"method": __doc__.split("\n\n")[0].strip() + " " + __doc__.split("\n\n")[2].strip(),
              "run": str(run.resolve().relative_to(ROOT)), "apps": {}}
    with tempfile.TemporaryDirectory() as symfs:
        (Path(symfs) / "inputs").mkdir()
        for app in ("iced", "gpui", "rune"):
            (Path(symfs) / "inputs" / f"nt-{app}").symlink_to((bins / f"nt-{app}").resolve())
        for app in ("iced", "gpui", "rune"):
            layers, syms, threads = collections.Counter(), collections.Counter(), collections.Counter()
            total_ns, frames, rounds = 0, 0, 0
            for sample_file in sorted(run.glob(f"wheel/full/{app}/round-*/sample.json")):
                s = json.loads(sample_file.read_text())
                if s["round"] == 1:
                    continue
                rounds += 1
                frames += (s.get("wheel") or {}).get("frames") or 0
                for comm, period, sym, dso in samples(sample_file.parent / "perf-wheel.data", symfs):
                    total_ns += period
                    layers[layer(app, comm, sym, dso)] += period
                    syms[(clean(sym)[:140], dso.split("/")[-1])] += period
                    threads[comm] += period
            report["apps"][app] = {
                "rounds": rounds, "cpu_ms_sampled": round(total_ns / 1e6, 1), "frames": frames,
                "cpu_ms_per_frame": round(total_ns / 1e6 / frames, 2) if frames else None,
                "layers_pct": {k: round(100 * v / total_ns, 1) for k, v in layers.most_common()},
                "threads_pct": {k: round(100 * v / total_ns, 1) for k, v in threads.most_common(6)},
                "top_symbols": [{"pct": round(100 * v / total_ns, 1), "symbol": s, "dso": d}
                                for (s, d), v in syms.most_common(top)],
            }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    for app, r in report["apps"].items():
        print(f"== {app}: {r['cpu_ms_sampled']} ms sampled over {r['rounds']} rounds; threads {r['threads_pct']}")
        for k, v in r["layers_pct"].items():
            print(f"   {v:5.1f}%  {k}")
        for t in r["top_symbols"]:
            print(f"      {t['pct']:4.1f}%  {t['symbol'][:110]}  [{t['dso']}]")


if __name__ == "__main__":
    main()
