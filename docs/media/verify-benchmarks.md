# Verify the article benchmarks

## The X post's numbers come from one file

Every number in the X post ([template](../blog/x-post.tmpl.md) → [rendered](../blog/x-post.md)) and in its three explainer charts comes from [article-numbers.json](article-numbers.json). The readable version is [article-numbers.md](article-numbers.md). Nobody types a number into the post: the template holds `{{key}}` placeholders, and rendering fails on an unknown key.

```sh
python tools/media/article_numbers.py --extract .cache/iso-test/out/<headful run>   # raw samples -> headful-165-runs.json
python tools/media/article_numbers.py                                               # -> article-numbers.json / .md
python tools/media/article_numbers.py --render docs/blog/x-post.tmpl.md docs/blog/x-post.md
python tools/media/render_explainers.py    # startup-gantt.png, scroll-budget.png (Pillow)
python tools/media/render_real_screen.py   # real-screen.png, with the Chromium reference column
```

The same rules apply to every app:
- **Warm runs only.** Round 1 of each rotated six-round run is the cold proxy.
- **Ratios per run, then summarized.** For example, CPU per drawn frame is each run's CPU seconds over its own frame count. A ratio of medians is never used.
- **Median, min–max and n** for every value. Nothing is dropped, and timed-out waits are listed separately.
- **Ties.** The best median is highlighted. Another app ties only when its median falls inside the best app's min–max range, so a noisy app can't earn a tie through its spread.

Sources behind the file:
- **The real screen** is [headful-165-runs.json](headful-165-runs.json). That's the live Hyprland session on the laptop's own 165 Hz panel, AC power, the same saved feed and clip for every app. Runner: `tools/iso-test/headful.py`.
- **The startup Gantt** uses [startup-clock-runs.json](startup-clock-runs.json): the private 60 Hz test rig, with a fixed 96 ms replay delay, and per-stage Rust marks plus the compositor's map event.
- **Chromium's startup lane** uses [chromium-startup-trace.json](chromium-startup-trace.json): Chromium's own `--trace-startup`, fresh profile, live YouTube. Runner: `tools/iso-test/web-startup/`.

## Other recorded trials

Start with the recorded trials. The [article](../blog/x-article.md) reports several workloads, each with its own timing endpoints.

| Claim | Recorded data | What to check |
|---|---|---|
| Live YouTube timing and resource use | [Live trials](live-ten-results.json) | Filter `trials` by client, prefetch mode, and AC power. Recompute the summary with the command below. |
| Native startup, scrolling, and local playback | [Local fixture trials](local-ten-results.json) | Group by `app` and take the median for the metric. The saved Home feed and local clip remove network delivery from this comparison. |
| Updated native toolkit builds | [Updated laptop fixture trials](local-ten-updated.json) | Compare the ten warm rounds within each suite. Playback and memory use full prewarm. The wheel suite leaves prewarm off. Regenerate with `python tools/media/render_laptop_benchmark.py` (Pillow). |
| Chromium column in the laptop chart | [Chromium reference data](laptop-chromium-reference.json) | Five browser runs per metric. Home is the signed-out empty state, playback uses the browser frame callback, and scroll frame counts are presented frames. The archive paths identify the launch, wheel, and instruction-count runs. |
| First frontend builds | [T3 Code turn usage](t3-first-build-usage.json) | Regenerate with `python tools/media/render_build_cost.py` (Pillow). The sums cover the three build tasks through first delivery, including earlier attempts and excluding later work. |
| GPUI Home topic bar optimization | [GPUI before/after trials](gpui-retained-wheel.json) | Compare the four `gpui-before` and four `gpui-after` observations for `cores` and `instructions`. The iced and Rune rows used the same wheel workload. |
| iced background font setup | [Font A/B trials](iced-font-startup-ab.json) | Pair `background` and `first-use` by `pair`. A positive first-use minus background time means background setup was faster. A difference between group medians and a median of paired differences are different statistics. |

## Verify the live YouTube card

From the repository root:

```sh
python tools/media/verify_live_results.py
uv run --with pillow --no-project python tools/media/verify_live_results.py --output .cache/viz/out/intel-live-resource-card.png
```

The verifier checks the counts, mean, median, minimum, and maximum against the first ten eligible observations per condition and metric in their recorded order. A valid early observation can contribute search or first-play timing. Whole-run counters require a completed journey. Battery and mixed-profile reruns remain visible in the trial log.

The card uses `iced-1`, `gpui-1`, and `rune-1` for native clients with hover prefetch enabled and `chromium-auto` for YouTube in Chromium. It highlights the lowest displayed CPU and memory values, including ties at the displayed precision. GPU-engine activity describes utilization. A highlighted value is a minimum in these samples.

When the original local capture directory is available, also verify the playback receipt for every eligible attempt:

```sh
run=$(python -c 'import json; print(json.load(open("docs/media/live-ten-results.json"))["run"])')
python tools/media/verify_live_results.py --receipts ".cache/iso-test/out/$run"
```

The receipt check confirms that each recorded player advanced on the expected upload. The original run directory holds capture timings, sampled compositor pixels, resource logs, and counter files for inspecting individual trials. The summary and card checks use the per-run values in the JSON and can run without that capture directory.

## Interpret the numbers

- **Live playback** uses the display endpoint for all four clients. First play runs from clicking the first designated upload in search results to the recognizable opening logo. Second play runs from clicking the other upload after returning to results to its opening sky shot. The second clip fades in. Chromium's earlier frame callback has a separate counter and can precede the on-screen landmark.
- **Native startup** separates window map, Home paint, and first picture from the player. The local player test prewarms the player. The font A/B changes one iced startup setting and leaves the cause of the cross-toolkit gap open.
- **CPU and memory** in the cost card cover launch through second play. CPU counters cover user-space work across the app process tree. PSS splits shared pages proportionally. Intel GPU memory is sampled resident shared system memory attributed to DRM clients and can overlap process RAM.
- **Slow-motion footage** illustrates renderer events. The GPUI benchmark uses separate runs with tracing disabled. The [renderer guide](../../tools/viz/README.md) describes the trace hooks and how to rebuild the clip.

See the [isolated runner](../../tools/iso-test/README.md) for fixture-based reruns and the [fairness notes](fair.md) for configuration and timing details.
