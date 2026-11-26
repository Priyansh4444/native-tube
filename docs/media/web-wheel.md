# Scrolling live YouTube in Chromium, matched to the native wheel suite

This page measures what a viewer feels when scrolling YouTube in a browser. The setup is the
same one the native apps were scrolled in for [the matched benchmark](fair.md). It uses the same
`nt-iso` image, the same private 1280×800 60 Hz Sway output and the same Intel render node. The
same `nt-input` virtual pointer sends the same sequence: 15 wheel notches down, then 12 up,
0.1 s apart.

Run it with `tools/iso-test/web-wheel.sh`. The run below is
`.cache/iso-test/out/web-wheel-CoMIKmbr`. An earlier run with the same probe gave the same
medians to within 0.1 fps and 0.01 cores.

## Results (laptop, on AC power, Chromium 158)

Each value is the median of rounds 1–5, with the observed range in brackets. Round 0 is held
out as the cold proxy, as in `fair.md`.

| Metric | Chromium + live YouTube | Cold (round 0) |
|---|---:|---:|
| Frames shown per second while scrolling | 59.3 (58.4–59.8) | 56.9 |
| p95 interval between shown frames | 17.1 ms (17.1–17.2) | 17.4 ms |
| Longest interval between shown frames | 37.7 ms (17.4–46.6) | 53.4 ms |
| Missed 60 Hz refreshes per 3 s scroll | 1 (0–2) | 7 |
| CPU, whole browser process tree | 0.66 cores (0.59–0.81) | 1.24 cores |
| PSS, whole browser process tree, after scrolling | 787 MiB (784–788) | 791 MiB |

For the native apps in the same setup:

- **Frame rate.** They drew 58.0–60.3 fps, with p95 frame intervals of 17.5–19.3 ms. These come
  from the battery follow-up in `fair.md`. On AC with prewarm off, they drew 160–163 frames in
  the 2.7 s wheel phase.
- **CPU.** On AC with prewarm off they used 0.203 cores (iced), 0.340 (GPUI) and 0.192 (Rune).
- **Memory.** Their Home idle PSS was 66–177 MiB.

Chromium scrolled as smoothly as the native apps and used about 2–3.5 times their CPU. Its
memory sits in a different range altogether, although it was measured at a different moment:
right after scrolling, not at Home idle.

## How it was measured

- **Browser.** Fresh, signed-out Chromium profile in kiosk mode, with a 1280×800 viewport at
  DPR 1. Audio is muted. Each pass loads one live page,
  `youtube.com/results?search_query=blender+big+buck+bunny`; signed-out Home has no feed to
  scroll. The probe waits for at least 12 result links, then scrolls the page six times, with
  700 ms of rest at the top before each round.
- **Input.** Each notch is a real `wl_pointer` axis event from the compositor's virtual pointer,
  so Chromium does its normal wheel handling and smooth-scroll animation. Every round must see
  27 trusted wheel events in the right directions, and must end at `scrollY = 360` (15 × 120 − 12 × 120). The page must stay visible. In
  every round the first and last notch arrived 2.68 s apart.
- **Frames.** Counted from `Display::FrameDisplayed` in a Chrome trace taken between
  `performance.mark` calls around the scroll, in the first pass. Missed refreshes are the gaps
  longer than one 16.67 ms vsync.
- **CPU and PSS.** Taken over the same window in a second pass with tracing off. Tracing added
  0.10–0.14 cores in the two runs. CPU is `/proc` ticks for the whole browser process tree; PSS is the tree's
  `smaps_rollup` total.
- **Host.** One-minute load at the start was 2.35.

## Why the earlier extension measurements were dropped

The first attempt drove YouTube in the owner's own browser through the browse extension. Its
numbers are not valid:

- Agent tabs open in the background, where Chromium throttles rendering to about 1 fps, even
  with `keepVisible`.
- Each `mouse.wheel` call sent a burst of synthetic events and waited for the scroll to finish.
  The 27 notches took 12.9 s instead of 2.7 s.
- The timings came from page `requestAnimationFrame` callbacks, not frames actually shown.
- The owner's signed-in profile, other tabs and ad blocker also shared the measurement.

Chromium's own `ScrollJankV4` trace metric marks 25 of 27 updates as janky
(`MISSED_VSYNC_DURING_FAST_SCROLL`, about 5 vsyncs each). This is an artifact of discrete
wheel input. The metric only looks at input-driven frames, and notches 100 ms apart leave 6
vsyncs between inputs. Frames shown in between come from the smooth-scroll animation, and
those arrived every vsync. So the table above uses shown frames, not this metric.
