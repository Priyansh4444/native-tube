# Detailed benchmark notes (older test-rig runs)

> This is the long, detailed write-up from the earlier rounds, measured mostly on the private 60 Hz test screen. The published post is [x-post.md](x-post.md). Its current numbers (ten runs on the real 165 Hz panel) are in [article-numbers.md](../media/article-numbers.md). Where the two disagree, trust the newer numbers.

![Observed results and implementation trade-offs across the three NativeTube builds](../media/charts/framework-observations.png)

The updated native clients opened the same local clip in **70–84 ms** with full prewarm. Giving libmpv its own Wayland surface for GPU rendering cut CPU instructions per video frame by **16–19×** across the three clients. Stripped release binaries at the NOW checkpoint were **29.6 MiB** for iced, **52.7 MiB** for GPUI, and **42.2 MiB** for Rune.

[MEDIA: .cache/viz/out/cover.png · One shared Rust core feeding three native UI toolkits: iced, GPUI, and Rune.]

---

## 1. The Same App, Three UI Architectures

[MEDIA: .cache/viz/out/Demo.mp4 · NativeTube in ten seconds. Home in iced, search in GPUI, and related playback and captions in Rune.]

I built **NativeTube**, a signed-out desktop YouTube client with Home feeds, search, watch pages, related videos, scrubbing, and keyboard navigation, in iced, GPUI, and Rune. Later sections use the older pins unless they say otherwise.

### Builds

| Role | When | iced | GPUI | Rune |
|---|---|---|---|---|
| Older matched measurements, including the live YouTube ten-run | 2026-11-27 for the live ten-run. AC power. The runner rotated which client started each round. | 0.14 | `gpui-pre` 0.3.12 and `gpui-component` 0.9.1 | `anomalyco/rune` `4fbd2d6` |
| Newer laptop chart | 2026-11-28. Eleven rotated rounds, round 1 held out, n = 10 warm. AC, Intel GPU. Full prewarm for latency and memory. Prewarm off for the wheel. | 0.14.0 (`iced_widget` 0.14.2, `iced_wgpu` 0.14.0, wgpu 27.0.1) | `gpui-pre` 0.3.14 and `gpui-component` 0.11.0 (wgpu 30.0.1, retained Home topic bar) | `07bf8c5` (wgpu 30.0.1, 8 patched crates) |

Chromium in the newer laptop chart is a separate five-run live reference on Chromium 158. The live ten-run used Chromium 158.0.8127.88. Neither browser column is a native build. Raw trials: [older local ten-run](../media/local-ten-results.json), [newer laptop chart](../media/local-ten-updated.json), [live YouTube](../media/live-ten-results.json), [Chromium reference](../media/laptop-chromium-reference.json).

All three use the same Rust core for networking, image caching, scroll physics, and `libmpv` playback. I focused on my laptop’s Intel integrated GPU because it reflects typical desktop and laptop playback, where the graphics hardware handles rendering while the CPU runs the app. In the native fixture runs, each client used the same recorded feeds and local video. Each frontend still decides when to lay out a view, mount thumbnails, and repaint.

### How each framework updates the UI

[MEDIA: .cache/viz/out/NativeTube-Scroll-Trace.mp4 · The real clients scroll at quarter speed. Yellow follows View, purple follows Layout, and green follows Draw. The outlines mark visible feed regions and the counts come from instrumented hooks.]

The iced Draw counter keeps ticking after the cards stop moving because the recording had its diagnostic probe enabled. The probe schedules a redraw about every 100 ms, so Draw advances while View and Layout stay put. In a rerun with the probe off, the repeating tail disappeared. One last frame remained at about 1.56 seconds after the wheel request, consistent with iced’s timer to hide the scrollbar. [iced’s probe timer](../../apps/iced/src/scroller.rs#L880)

[Try the interactive UI trees](../../tools/viz/framework-updates/index.html). For a longer walk-through of GPUI’s retained state and what `render()` does with it, watch the [immediate vs. retained mode chapter of *Discord’s Rust Rewrite Uses This Next-Level Framework*](https://www.youtube.com/watch?v=tNiHfcaqPcY&t=571s).

Picture the YouTube Home feed in the animation above. The animation illustrates what runs during a scroll. The benchmark results come from timed runs of the apps. When you scroll, the screen splits into two regions:

- The **chrome** is the Search bar and the Home/Library sidebar. It doesn't move.
- The **feed** is the grid of video cards plus the scrollbar thumb. It moves.

Every UI toolkit turns app state into pixels in three stages:

- **View** decides *what* is on screen: which cards exist, and the thumbnail, title, and channel name inside each.
- **Layout** decides *where* each thing goes: it measures text and gives every card a rectangle.
- **Draw** turns those rectangles into GPU (or CPU) drawing commands, and clips the feed to its viewport. A scroller can apply its offset here or account for it during Layout.

A few more terms:

- **Dirty** means "this part is out of date and must be recomputed." In GPUI, the app calls **`notify()`** on an entity to tell the runtime that it changed. Views that read it may need to run again.
- **Cached chrome** means the app can reuse the work from an earlier frame for the Search bar and sidebar.
- A **message** is a value describing an event ("scrolled by 40 px") that the app handles in one central `update` function before rebuilding its view.
- Rune's **`Live`** is signal-like. The app wires a value to a property such as the feed's offset. Rune can sample the new offset and redraw the feed using the existing view.

Declarative describes how you write the UI. Retained describes what the framework keeps across frames. iced’s Elm-style `view` describes widgets declaratively and iced keeps a persistent tree of widget state. GPUI retains entities, including views with their own state, and can regenerate their element descriptions when invalidated. Rune keeps keyed nodes and can update bound properties on those nodes. In an immediate-mode toolkit like egui, app code describes the widget interactions again each pass, while the framework can still store details such as focus. [iced widget continuity](https://docs.rs/iced/0.14.0/iced/widget/keyed/index.html) · [GPUI notifications](https://github.com/zed-industries/zed/blob/main/crates/gpui/src/app/context.rs) · [Rune’s retained tree](https://github.com/anomalyco/rune/blob/dev/PLAN.md) · [egui’s immediate-mode model](https://github.com/emilk/egui#why-immediate-mode)

NativeTube keeps a **band** of cards mounted, a few rows above and below the viewport. A short scroll only changes the offset: the same cards stay mounted, so in principle only Draw has to run. A longer scroll crosses the band's edge, and the app must mount the incoming rows, which means View and Layout for them, before drawing.

| Scroll event in NativeTube | iced | GPUI | Rune |
|---|---|---|---|
| Offset changes inside the mounted band | No message. Custom scroller reuses view and layout and shifts children in Draw (`with_translation`). | `notify()` on `PageView` marks the feed dirty, so the feed view is rebuilt and Taffy lays it out, then Draw. Chrome stays cached. | `tx.live_only()` skips View and Layout. Draw samples the `Live` offset and thumb rectangle. |
| Scroll crosses the band edge | Send a `Message`, run `update` and `view`, lay out the new band, draw. | Same as above: feed view and Taffy layout, now with new card IDs. Chrome stays cached. | Structural view commit mounts the new band, lays it out, draws. |

**iced** (`apps/iced/src/scroller.rs`) is message-driven: normally an event becomes a `Message`, `update` changes state, and `view` builds a new widget tree. NativeTube's custom scroller skips that loop for movement inside the band. It updates its own offset, asks for a redraw, and draws the visible children at their existing layout positions. Crossing the band edge sends a `Message` so the app rebuilds. Even on the fast path, iced still visits and draws the visible widgets.

**GPUI** (`apps/gpui/src/app.rs`, `apps/gpui/src/content.rs`) retains entities between frames. The app calls `cx.notify()` when one changes, which marks its views dirty. NativeTube's `PageView` computes each card's position from the scroll offset, so every pixel-snapped offset change notifies `PageView` (and the root that positions the player). The same entity survives while its `render()` produces elements for the next layout. As a result the feed's View and Layout run on every changed scroll tick, even when the same cards stay on screen. This repetition follows from splitting the work this way in NativeTube. A paint-time transform could reuse the geometry, as the iced and Rune examples show. We measured the GPUI build that uses the layout path.

**What I had to ask the agent to change.** The first pass explained what GPUI retains. I had to point the agent back to the retained-mode example and ask it to apply the idea to the GPUI client. The earlier implementation rebuilt the fixed Home topic bar every time it rebuilt the scrolling page. The patch gives the bar its own cached entity. Scrolling still invalidates the moving feed, while topic, geometry and horizontal scroll changes can invalidate the bar independently. GPUI keys cached paint and hit-testing by screen bounds and clipping, so reusing that cache for moving cards would need a different approach.

In four rotating runs per build of the same 27-notch fixture scroll on battery, GPUI's median CPU use went from **0.397 to 0.349 cores**, about **12% lower**. Retired instructions dropped from **2.76 to 2.65 billion**, about **4% lower**, while the app continued to draw about **58 frames per second**. iced and Rune both used about **0.25 cores** in the same test. The slow-motion capture shows the moving feed running through `PageView` while the fixed topic bar stays cached. [Per-run benchmark data](../media/gpui-retained-wheel.json)

**Rune** (`apps/rune/src/view.rs`, `apps/rune/src/scroller.rs`) mixes both ideas. An event handler gets a `Tx` that collects its effects. `tx.live_only()` sets one Boolean telling the runtime nothing the view reads has changed, so View and Layout are skipped. The feed's translation (`live_offset`) and scrollbar thumb (`live_rect`) are bound to `Live` values. At the pinned revision, `Live::set` swaps a 128-bit word without allocating; an unchanged write returns without waking anyone. On a live frame Rune walks the retained nodes, samples the bound values, and paints. Crossing the band edge triggers a normal structural view commit. ([Rune's numeric `Live` source](https://github.com/anomalyco/rune/blob/4fbd2d6ac4dd12595dd8ed0b7849b28a309c7c00/crates/rune/src/live.rs) · [Rune's frame sampling](https://github.com/anomalyco/rune/blob/4fbd2d6ac4dd12595dd8ed0b7849b28a309c7c00/crates/rune/src/runtime/motion/live_latch.rs))

If you know React, iced’s normal path may feel familiar. A state change can run the view function again and reconcile its output with the existing UI. GPUI’s `notify()` explicitly tells the runtime which entity changed, so the affected views can rerun. Solid developers can picture a signal bound to a transform. In Rune, the existing node samples its updated `Live` value during frame processing. [React’s render and commit guide](https://react.dev/learn/render-and-commit)

**Reading the charts.** CPU instructions retired counts the individual user-space instructions the processor completed. The video divides that count by the number of UI frames the app drew during the scroll. The second chart reports CPU-seconds used per wall-clock second. One full core would read 1.0. Both charts cover the whole app during the same 27-notch scroll. Section 4 includes the frame counts, thumbnail data and CPU milliseconds per drawn frame.

*Rune `Live` microbenchmark.* On the laptop on battery (release build, nine batches of 4 million calls on one logical CPU), `Live<[f32; 2]>::set` took a median **12 ns** per call for an unchanged value with no listeners, **21 ns** for a changing value with no listeners, and **40 ns** for a changing value bound to one runtime with a wake already pending. These include loop overhead and exclude wake delivery, sampling, and paint. ([Benchmark source](../../bench/rune-live-publication.rs) · [Raw samples](../../bench/results/rune-live-publication.json))

---

## 2. How the Video Path Changes CPU Cost

Originally, `libmpv` decoded frames into CPU memory, and each toolkit uploaded them as textures and redrew the window. At 848×476, one uncompressed RGBA picture is about 1.6 MB (~48 MB/s at 30 fps).

I moved video to a Wayland subsurface. On the laptop, `libmpv` renders into its own GPU surface, and the compositor places that surface behind a transparent area in the UI.

[MEDIA: .cache/viz/out/FramePathStill.png · Software copies each 848×476 RGBA frame (~1.6 MB) through RAM and the UI toolkit. With a Wayland subsurface, libmpv renders directly into a separate compositor surface below the transparent hole.]

That single architectural change dwarfed every toolkit difference:

- **Intel GPU laptop (shipped defaults, matched rerun):** the native apps used **0.087–0.100 cores** on the subsurface path vs. **0.418–0.422 cores** on forced software. The CPU retired **1.16–1.41 million instructions per rendered video frame** on the GPU path vs. **22.1–22.4 million** on forced software, a **16–19× reduction** across all three clients.
- **Battery life remains an open question.** In the earlier AC counter study, package energy varied enough that the idle and playback readings overlapped.

---

## 3. Startup and Time to First Frame

[MEDIA: .cache/viz/out/FirstFrameRealTime.mp4 · One video open per app at normal speed, recorded before the matched benchmark below.]

I matched the comment loading, prewarm timing, and first-frame markers. I also fixed double thumbnail decoding in Rune at 2× scale and sent iced’s scripted wheel events through its normal scroller.

The matched laptop suite used the same recorded fixtures and local 720p30 clip across the three apps. The first run was on AC power:

| Full prewarm, laptop | iced | GPUI | Rune |
|---|---:|---:|---:|
| Window map | 100 ms | 176 ms | 126 ms |
| Home loaded | 167 ms | 318 ms | 180 ms |
| Click to first frame | 108 ms | 105 ms | 96 ms |
| Local-clip switch | 49 ms | 53 ms | 44 ms |

These are medians of five warm repeats after round 1. Under matched full prewarm, the first-frame and local-clip switch ranges overlap across all three apps. The switch reuses a running player and local clip. Prepared live-stream switching was outside this test.

The similar times make sense given the path to the first picture. Under full prewarm, each frontend hands the same local 720p30 clip to the same libmpv player and Wayland video surface. The surface presents video independently of the toolkit’s UI redraws. The fixture harness uses app marks, and the toolkits emit them at different points in their frame pipelines. A 60 Hz refresh takes 16.7 ms, larger than the gap between their first-play medians. The live comparison below uses one compositor observer for all clients. [Audit of the fixture markers](fairness/neon.md)

![Updated Intel laptop benchmark with a live Chromium reference](../media/charts/laptop-updated.png)

The chart shows a later rerun with iced 0.14.0, GPUI 0.3.14 and Rune 07bf8c5. Its trials are in the [updated laptop data](../media/local-ten-updated.json). The earlier ten-run AC fixture set used the original framework versions. In that set, first-play medians were **96.1, 94.7 and 95.8 ms** for iced, GPUI and Rune. Means were **100.1, 100.2 and 95.7 ms**. The runs span about 72–138 ms across the three clients. A mean can move by several milliseconds with just a couple of slower runs. The median CPU instructions per drawn frame were **8.56, 17.42 and 8.22 million**. Near-identical frame pacing can hide substantially different CPU work. See the [ten-run local data](../media/local-ten-results.json).

Live search has a similar shared path. All three frontends call the core’s search request and parser, then lay out the returned rows. Playback over live YouTube adds stream metadata, media delivery, buffering and the opening picture itself. In the live tour, first play starts at the first result click. Second play starts at the click on a different upload when the earlier session already played a video. Compare clients and prefetch settings within each row. The second upload fades in on a different image, so the gap between the rows also includes the choice of upload.

Chromium’s preloading code uses pointer hover as one navigation signal. I applied that idea to player metadata in NativeTube. After 250 ms over a card, the Rust core can fetch one likely video’s player response. Watch starts loading its media on selection. Thumbnail preview and Watch can share the player response while selecting different video qualities. That avoids a duplicate metadata request when both use the same prediction. Decoder and GPU-surface prewarm are separate settings. [Chromium preloading code](https://github.com/chromium/chromium/blob/main/content/browser/preloading/preloading_decider.cc)

### Ten runs per setting on live YouTube

[MEDIA: .cache/viz/out/SideBySide-YouTube-Verified.mp4 · Four dark-mode recordings show the same wheel gesture, refined search, and both uploads. The individual timers come from the filmed attempts. The end card uses separate AC benchmark medians.]

I ran ten initial attempts per setting on the laptop’s Intel GPU on AC power. Each native client used full player prewarm with metadata prefetch switched off and on in separate runs. Chromium used its normal site behavior. The raw data identifies reruns under other power modes. The tables use AC with the balanced profile. Every selection used about 700 ms of pointer dwell. 74 of 74 attempts reached playback, with 70 valid first-play timings and 70 valid second-play timings.

The tables show **median / mean** over the first ten valid samples per setting and metric. The runner rotated which client started each round. The report keeps the incomplete attempts and the later AC reruns.

| Client and hover prefetch | Search (ms) | First play (ms) | Second play (ms) | Scroll CPU (cores) |
|---|---:|---:|---:|---:|
| iced, off | 591 / 590 | 634 / 628 | 978 / 1,014 | 0.20 / 0.20 |
| iced, on | 633 / 636 | 229 / 233 | 883 / 888 | 0.21 / 0.21 |
| GPUI, off | 560 / 588 | 627 / 620 | 979 / 984 | 0.26 / 0.26 |
| GPUI, on | 568 / 555 | 246 / 229 | 893 / 908 | 0.26 / 0.26 |
| Rune, off | 567 / 575 | 642 / 644 | 1,217 / 1,217 | 0.18 / 0.18 |
| Rune, on | 588 / 591 | 229 / 225 | 974 / 974 | 0.19 / 0.19 |
| Chromium, site-managed | 1,054 / 1,070 | 557 / 552 | 1,179 / 1,171 | 1.55 / 1.49 |

Hover prefetch cut median first-play latency by 406 ms, 381 ms and 413 ms in iced, GPUI and Rune, respectively. Watch adopted the prefetched response in all 30 first-play runs with prefetch enabled. Counting from pointer placement also leaves median differences of 403, 381 and 414 ms under this fixed-dwell protocol. Faster clicks leave less time to fetch the metadata in advance. Chromium’s result reflects the site’s own behavior. The earlier 406 ms median came from the browser’s first content-frame callback in a search-ready session. In this run Chromium’s equivalent callback was **368 ms**, and the recognizable opening logo on the compositor was **557 ms**. The logo appeared a median **185 ms** after the callback within the same attempts. The delay can include the video’s opening frames as well as the browser’s presentation path. The client comparison uses the same on-screen landmark for every app.

![Whole-run live YouTube resource use](../media/charts/live-youtube-cost.png)

| Client and hover prefetch | CPU cycles (billions) | CPU instructions (billions) | Peak RAM PSS (MiB) | GPU render engine (%) | GPU video engines (%) | Peak GPU resident memory (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| iced, off | 3.69 / 3.71 | 6.27 / 6.29 | 261.8 / 262.2 | 2.02 / 2.02 | 1.76 / 1.72 | 234.3 / 235.1 |
| iced, on | 3.87 / 3.81 | 6.51 / 6.44 | 264.8 / 265.7 | 2.09 / 2.10 | 2.19 / 2.17 | 239.5 / 238.7 |
| GPUI, off | 4.04 / 4.10 | 6.79 / 6.90 | 310.2 / 310.8 | 2.14 / 1.98 | 1.81 / 1.96 | 224.2 / 223.3 |
| GPUI, on | 3.99 / 4.05 | 6.53 / 6.63 | 310.4 / 310.4 | 2.18 / 2.20 | 1.94 / 1.93 | 226.1 / 226.1 |
| Rune, off | 3.43 / 3.46 | 6.57 / 6.70 | 232.3 / 233.3 | 2.51 / 2.42 | 1.44 / 1.58 | 206.8 / 203.5 |
| Rune, on | 3.41 / 3.42 | 6.48 / 6.60 | 231.6 / 232.2 | 2.45 / 2.43 | 1.84 / 1.74 | 197.1 / 196.9 |
| Chromium, site-managed | 54.75 / 54.64 | 77.88 / 77.83 | 1045.7 / 1036.9 | 1.73 / 1.65 | 1.10 / 1.20 | 290.3 / 289.4 |

The resource rows cover the whole scripted journey. CPU cycles and instructions are user-space counts across the application process tree. The scroll CPU sample also includes the lightweight resource sampler under the launch wrapper. Intel i915 supplies per-client engine time and resident shared-memory buffers. The engine figures express activity relative to elapsed time. The memory figures can overlap process RAM and count buffers shared by multiple clients. See the [per-run data and metric ranges](../media/live-ten-results.json), including the search, scroll, hover and one-second playback windows.

I repeated the open and wheel tests on the same laptop on battery. All 36 attempts completed. The first-frame ranges still overlap with full prewarm. The wheel runs had median p95 frame intervals of **17.5–19.3 ms**. Full ranges and the power settings are in [the matched benchmark notes](../media/fair.md).

For comparison, I scrolled live YouTube in Chromium 158 in the same setup, with the same 27 wheel notches. It used the same private 60 Hz output and virtual pointer, with a fresh, signed-out profile. Chromium’s p95 frame interval was **17.1 ms**. It used **0.66 cores** for its whole process tree, against 0.19–0.34 for the native apps, at **787 MiB PSS**. Method and ranges are in [the web scroll notes](../media/web-wheel.md).

Under each app's shipped default, iced and GPUI still overlap on click to first frame while Rune takes **224 ms** with prewarm off. With `NT_PREWARM=off`, **GPUI timed out twice in six laptop trials** (rounds 3 and 6 reached Ready and attached the Wayland surface, rendered zero video frames before the 12 s deadline, and then played after the video switched in both trials). Because of those two open timeouts, I left the prewarm-off ranking open.

**Did background font setup help iced start faster?** All three Linux builds used wgpu on the same Intel GPU. wgpu handles the graphics device and surface. Each toolkit still decides when to load fonts, create rendering pipelines and build its first view. NativeTube’s iced build starts font discovery on a background thread, where it can overlap window and graphics setup.

I tested iced with background font setup on and off in the same binary. Across twelve paired runs, median window-map time was **163 ms with it on and 171 ms with it off**. Home was **173 ms and 174 ms**, respectively, rounded independently. Some pairs favored each mode. The result leaves the earlier gaps between toolkits unexplained. [Font setup A/B data](../media/iced-font-startup-ab.json)

In the original laptop series, GPUI’s window mapped at 118 ms, compared with 61 ms for iced and 41 ms for Rune. The paired map-to-Home medians were another 90, 41 and 30 ms, respectively. A separate five-run Intel startup trace used a fixed 96 ms response delay to see where GPUI spent that time. Its renderer constructor took 43 ms inside the 64 ms window-open interval. Registering the bundled fonts took 0.07 ms and component setup took 2.6 ms. GPUI began its Home job after renderer setup, while iced and Rune overlapped the job with window startup. After feed decode, GPUI took another 75 ms to render Home. Deferring renderer work or overlapping the Home request would need an A/B, and the first layout still needs its own probe. [Startup measurements and method](native-tube-implementation-notes.md#what-happens-before-home-appears) · [Original laptop data](../media/local-ten-updated.json)

---

## How usable are these builds?

These are rough, signed-out prototypes. They can browse Home, search and play many public videos, but I still use the web client for everyday YouTube. Account subscriptions and synced history are outside these builds. Live playback also depends on YouTube's signed-out responses, so a successful timed run tells you little about reliability across videos, sessions or machines.

Player prewarm starts libmpv and prepares the video surface ahead of the click. In the earlier matched laptop runs, it added about 50–66 MiB of idle memory and roughly halved median time to the first picture among completed trials. With prewarm off, earlier GPUI missed the 12-second first-frame deadline in two of five warm attempts. Both sessions recovered on the second open. The updated 70–84 ms results use full prewarm and a local clip. Hover prefetch is separate. It can fetch video metadata before a deliberate click on live YouTube.

Video startup may trade memory for latency, but the 210 ms and 112 ms first-frame medians, and the 126 MiB and 162 MiB Home idle figures, come from separate archived iced performance-gate runs. I am not treating that gap as one controlled A/B. I’d test scheduling surface preparation on a clear playback intent, such as sustained hover, and measure fast clicks as well as idle memory. This prepares the player and surface. Fetching YouTube metadata ahead of the click is a separate optimization. [Surface prewarm results](../media/verify-benchmarks.md)

## 4. Scrolling: CPU Time and Instructions per Frame

[MEDIA: .cache/viz/out/ScrollRealTime.mp4 · One continuous scripted touchpad scroll in Rune, captured on the laptop at 60 fps and shown at normal speed.]

For the measured workload, I replayed 27 wheel notches with prewarm off and counted CPU time and user-space instructions per UI frame:

| Wheel workload | iced | GPUI | Rune |
|---|---:|---:|---:|
| Laptop cores | 0.203 | 0.340 | 0.192 |
| Laptop CPU ms / drawn frame (observed range) | 3.44 (3.13–3.91) | 5.75 (5.69–6.10) | 3.21 (3.01–3.87) |
| Laptop million user-space CPU instructions / drawn frame | 8.56 | 17.5 | 8.25 |
| Laptop UI frames drawn (observed range) | 160 (160–161) | 160 (159–162) | 163 (162–163) |
| Laptop million user-space cycles / drawn frame | 4.13 | 8.02 | 3.77 |
| Thumbnail data decoded during the scroll (MiB) | 4.93 | 5.93 | 4.95 |

In this earlier run, iced and Rune overlap on CPU cores, and GPUI uses more CPU than both. Rune retired slightly fewer instructions per drawn frame than iced.

During the same native scroll gesture, iced retired 8.58 million instructions per drawn frame, Rune 9.20 million, and GPUI 16.47 million. iced shifts existing card layouts and clips offscreen draws. Rune updates a retained scroll offset and rebuilds the view when a new band needs mounting. GPUI rebuilds the visible feed and lays it out as the offset changes. The counters measure the whole app, so they can’t tell us how much of the gap comes from layout versus drawing or thumbnail work. [iced scroller](../../apps/iced/src/scroller.rs#L645) · [GPUI feed](../../apps/gpui/src/content.rs#L364) · [Rune scroller](../../apps/rune/src/scroller.rs#L121)

GPUI’s feed rebuild is the clearest scroll target. It retired 16.47 million instructions per drawn frame, versus 8.58 million in iced and 9.20 million in Rune. Moving GPUI’s fixed topic bar into its own cached entity cut instructions by 4% in a separate A/B. I’d keep visible card elements and layout alive across small scrolls, update their offset, and rebuild when the mounted rows change. Then I’d repeat the 27-notch test and compare instructions and frame cadence. [GPUI scroll A/B](../media/gpui-retained-wheel.json)

For each warm laptop run I divided the wheel phase’s total process CPU time by its number of drawn UI frames, then took the median of five run-level ratios. Total CPU time is wheel duration multiplied by cores used. I computed cycles per frame the same way using the wheel-window `cycles:u` counter as the numerator. The viewports mount different numbers of cards, decode different amounts of thumbnail data, and use different antialiasing settings. There is no per-stage attribution in these totals.

For a YouTube viewer, the scroll metric to start with is **frame cadence**. Look at the p95 gap between frames and the share of frames that missed a refresh interval. Then use CPU time and instructions to explain how much work the app spent delivering that cadence. The wheel table covers the native clients on replayed inputs. The live YouTube browser run measured playback, so it supplies a separate reference point.

---

## 5. Memory: Idle and Playback Peaks Tell Different Stories

With full prewarm, iced had the lowest Home idle memory on the laptop. Rune had the lowest peak in the short playback scenario (Home, open a video, play for six seconds, then switch). The chart in Section 3 shows the updated laptop results.

| Full prewarm, process-tree PSS | iced | GPUI | Rune |
|---|---:|---:|---:|
| Laptop Home idle | 132 MiB | 227 MiB | 144 MiB |
| Laptop playback scenario peak | 276 MiB | 321 MiB | 238 MiB |

PSS apportions shared memory across processes. With its shipped prewarm-off default, Rune's laptop Home idle median was **80 MiB**. Flipping Rune to full prewarm raised idle memory to **144 MiB** and cut its first-open median from **224 ms to 96 ms**. Artwork, browser load, and longer multi-page tours carry different footprints.

---

## 6. Stability and Failure Modes

Our stability harness (`stability.py`) scored **100 (3/3 clean)** across all **30 assessable historical runs** (10 build × app cells, software path), and NOW switch checks found **0 black, 0 stale, 0 frozen frames** out of 9 per app.

At the earlier benchmark checkpoint, the incident catalog recorded **43 incidents** with fixes: **14** in `nt-core`, **7** iced, **7** Rune, **6** GPUI, and **9** orchestration/tooling. The two GPUI prewarm-off timeouts from the matched rerun are still open.

The first builds looked complete until I used them. These are the framework-specific bugs the agents missed and what we had to change.

![Framework incident counts for iced, GPUI, and Rune](../media/charts/framework-bugs.png)

The incident catalog records **7** in iced, **6** in GPUI, and **7** in Rune. That is the whole frontend list, not only the six stories below. Written notes under `docs/upstream/` cover **3**, **3**, and **1**. Core had **14** more, and tooling had **9**. A higher count is not a worse toolkit. Some entries are crashes, some are misses, and some are perf regressions.

- **GPUI font rendering.** The first Mac build showed no text. iced showed dots and Rune rendered readable text. On Linux, variable Roboto lost its weight distinctions in GPUI. We bundled static Regular, Medium and Bold faces and registered them with GPUI at startup. The weight problem went away without relying on whatever fonts happened to be installed. [Code or reproduction](../../apps/gpui/src/main.rs#L28)

- **GPUI crashed while hiding the cursor.** The agent simulated a keystroke inside a `PlayerView` callback. Dispatch ran synchronously and tried to update the same entity while GPUI still held it, so the app panicked. `Window::defer` moved dispatch outside that entity update. The minimal repro isolates the crash and the working callback. [Code or reproduction](../upstream/gpui-reentrant-keystroke.md)

- **GPUI touchpad momentum cut out.** On Wayland, GPUI dropped the event that says your fingers left the touchpad. Our fling code never got the signal to carry the motion forward. We patched the backend to pass it through as a zero-delta scroll-end event. That let the app distinguish a touchpad gesture ending from ordinary wheel notches. [Code or reproduction](../upstream/gpui-axis-stop.md)

- **iced search lost focus on click.** An adjacent icon grew from zero width when search gained focus. The row builder had skipped the zero-width child, so growing it moved the input to a different position in the widget tree. iced created fresh input state and the typed characters went nowhere. We overlaid the icon so the input kept its place. [Code or reproduction](../upstream/iced-focus-sibling-width.md)

- **Rune live text crashed in release.** The text builder accepted both wrapping and live updates. Rune’s scene commit asserted because live text uses a fixed layout box. We gave live chapter titles an explicit size and used a single-line fade for overflow. The repro also shows why ordinary truncation hits the same assertion. [Code or reproduction](../upstream/rune-wrapped-livetext.md)

- **Rune could leave the player black.** A decoded frame could arrive without waking the UI to reveal the video surface. Revealing the surface too early caused the opposite problem: a black rectangle before the new clip was ready. The fix requests a redraw when the frame arrives and reveals the surface after the matching video is ready. [Code or reproduction](../../apps/rune/NOTES.md)

---

## Trade-offs I would test next

These are hypotheses. Each one can help and can hurt. None of them is a reason to pick a toolkit.

### Startup

GPUI’s window showed up later than the other two in the newer laptop runs, about 118 ms against about 61 ms for iced and about 41 ms for Rune. Home took still longer after that, about 90 ms of paired map-to-Home time against about 41 ms and about 30 ms. Before the window exists, GPUI registers the three embedded Roboto faces and calls `gpui_component::init`. That is a real place time can go. I have not timed those calls on their own.

Doing that work up front has a point. The first GPUI build drew no text on macOS, and on Linux the variable font lost its weights. Bundling static faces and registering them at startup fixed both. The startup trace measured registration of the bundled faces at 0.07 ms. Font discovery, shaping and glyph atlas work can happen elsewhere in startup and need their own hooks.

The next measurement is to time font registration, component init, and the first feed layout separately, then defer the pieces Home does not use. The risk is a hitch the first time a deferred piece appears, which can feel worse than a slower open if it lands on a click.

### Scroll

On a short scroll the same cards stay mounted and only their offset changes. iced shifts the children it already laid out. Rune marks the gesture `live_only` and skips View and Layout. GPUI’s page stores positions from the offset and notifies the page view, so the feed view and Taffy layout run again on that tick. The fixed topic bar used to go with them. Giving it its own retained entity cut wheel-window instructions by about 4% in a separate battery run, from about 2.8 billion to about 2.7 billion, while the app still drew about 58 frames a second. The feed itself still rebuilds.

In the newer fixture runs the frame rate is the wrong score. GPUI’s p95 frame interval tied iced near 17.5 ms. The CPU work did not. GPUI retired about 16 million instructions per drawn frame, against about 8.6 million in iced and about 9.2 million in Rune. In the earlier wheel window, GPUI’s cycle count stayed near 1.2 billion after the topic-bar change, against about 0.7 billion for iced and Rune. Same gesture, more work, same cadence.

Rebuilding every tick keeps layout and hit testing matched to the offset, which matters when a row mounts or a thumbnail arrives. It also spends the CPU budget that the other two keep. Caching the topic bar is safe because it does not move. Caching the moving cards is the harder trade. GPUI keys cached paint by screen bounds, so a card that slides would miss that cache unless the offset is applied at paint time. I would try that and rerun the same wheel, watching instructions and the long frames, not only the frame interval.

### Player prewarm

Prewarm and hover prefetch are different switches. Prewarm starts libmpv and prepares the video surface before the click. Hover prefetch only fetches live metadata during the pointer dwell. In the earlier matched runs, full prewarm added about 50 to 66 MiB of idle memory and roughly halved local time to the first picture among the trials that finished. With prewarm off, GPUI missed the first-frame deadline in two of five warm attempts and recovered on the second open.

Paying that memory at idle is good when the next action is a click and you want the picture sooner. It is waste on a session that only scrolls Home. Waiting for a sustained hover is the middle path, and it fails the fast click that never hovers long enough. I am not treating the 210 ms and 112 ms first-frame figures, or the 126 MiB and 162 MiB idle figures, as one paired test. They come from separate archived gate runs.

The useful next test is a paired on and off, triggered by hover, with both the fast click and the idle memory in the same run. Until that exists, prewarm is a trade I can describe and not a number I can assign to one framework.

---

## 7. Building with AI Agents

Review and polish made up most of the follow-up work. The toolkits differed in what the agents could change quickly and what needed hands-on verification.

- **GPUI** ships layered chrome (`anchored()`, `deferred()`, blur, `PathBuilder`), yielding a **~20-line** heatmap and **~50-line** video hole, trading against runtime borrow panics and a ~30-line Wayland fling patch.
- **iced 0.14** needed zero patches and prevented the re-entrant mutable update that crashed GPUI, but taxed overlays with Elm `Message` plumbing plus hand-rolled ellipsis (`Clamp`) and 1×1 image-badge workarounds.
- **Rune** started most concise (**2,508 lines** at first delivery vs. GPUI's **3,045** and iced's **3,762**; now **10,631 / 12,653 / 13,518**) with natural reactive bindings, but needed manual theming and `[patch.crates-io]` forks (`winit`, `wgpu-hal`).

Across five usage-cap pauses and handoffs (Opus 5.5 → GPT 6.2 Sol → Gemini 4 Neon), I kept agents honest with an audited spec, frozen fixtures, headless virtual-pointer runs, mandatory screenshots, Bombadil-style property tests, and strict Clippy lints (`unwrap_used`, `expect_used`, `panic` denied, **zero** `#[allow]`/`#[expect]` in our own code; only the vendored GPUI patch keeps upstream's).

---

## 8. Benchmark Methods and Detailed Results

### Earlier normalized CPU and per-unit instruction tables

CPU share is `CPU-seconds ÷ wall-seconds ÷ logical CPUs` (16 logical CPUs on the laptop), covering the benchmarked app or browser process and excluding the compositor. "Cores busy" is `CPU-seconds ÷ wall-seconds`. The legacy tables below use the earlier three-run study. The matched results in sections 2–5 come from the later six-round rerun. Here, parenthetical deltas compare against that machine's software `ntctl play` baseline.

**Playback (local 30 fps 720p H.264 clip):**

| Machine | Path | App | Cores busy (Δ) | Machine % (Δ pp) | M instr / video s | M instr / expected frame | Instr / frame-pixel |
|---|---|---|---:|---:|---:|---:|---:|
| Laptop | GPU | iced | 0.105 (−0.257) | 0.65 (−1.60) | 35.26 | 1.18 | – |
| Laptop | GPU | GPUI | 0.101 (−0.261) | 0.63 (−1.63) | 35.29 | 1.18 | – |
| Laptop | GPU | Rune | 0.095 (−0.267) | 0.59 (−1.67) | 32.75 | 1.09 | – |
| Laptop | Software | iced | 0.451 (+0.089) | 2.82 (+0.56) | 654.58 | 21.82 | 54.06 |
| Laptop | Software | GPUI | 0.452 (+0.091) | 2.83 (+0.57) | 652.49 | 21.75 | 53.88 |
| Laptop | Software | Rune | 0.441 (+0.080) | 2.76 (+0.50) | 657.45 | 21.92 | 54.29 |
| Laptop | Software | `ntctl play` | 0.362 | 2.26 | 705.43 | 23.51 | 25.51 |

On the laptop, playback CPU samples (battery) and instruction samples (AC) come from separate run sets. The per-pixel column spreads all measured work (including fixed decoding and UI) across target pixels (848×476 for the apps, 44% of `ntctl play`'s 1280×720).

**Scrolling, Home reload, and related opens:**

| App | Laptop wheel cores / machine % | Laptop wheel M instr / s | Laptop wheel M instr / drawn frame | Laptop M instr / Home reload | Laptop M instr / related open→mark |
|---|---:|---:|---:|---:|---:|
| iced | 0.266 / 1.66 | 569.72 | 9.45 | 173.43 | 154.72 |
| GPUI | 0.444 / 2.77 | 1,117.05 | 18.65 | 252.05 | 185.14 |
| Rune | 0.211 / 1.32 | 374.73 | 6.22 | 178.11 | 205.70 |

(Note on wheel denominators: `normalized.md` divides by `counters.json`'s active scenario seconds, yielding 570 / 1,117 / 375 M/s; `docs/media/README.md` divides by full counter wall time, yielding 568 / 1,112 / 374 M/s.)

### Per-core CPU splits and the `ntctl` IPC paradox

[MEDIA: .cache/viz/out/PerCoreStill.png · Forced software playback, by instructions retired rather than scheduled time: P-cores retire 35.1–38.8% of each app's instructions and 39.9% of ntctl's, so the extra work isn't a scheduling artefact.]

Our laptop runs an Intel Arrow Lake-P hybrid CPU (`cpu_core` P-cores, `cpu_atom` E-cores, `cpu_lowpower` LP-E cores). `perf stat -p` recorded unscaled user-space counts per PMU and summed them; in the normalized aggregate, each median total carries the PMU partition from its own observed run rather than independent per-PMU medians.

In forced software playback, standalone `ntctl play` retired **more** total instructions (**7,065.18 M**) than any GUI app (**6,525–6,575 M**), yet used **18–20% fewer cycles** (**3,741.26 M** vs. **4,591–4,695 M**) and less battery CPU (**0.362 cores / 2.26%** vs. **0.441–0.452 cores / 2.76–2.83%**). Per-PMU scheduled-time shares refute P/E-core scheduling as the cause: `ntctl` (P 23–30%, E 53–54%, LP 16–22%) matched the apps (P 22–31%, E 52–62%, LP 13–20%). Instead, `ntctl` never calls `set_target_size` and decodes full **1280×720** at **1.89 IPC** (**25.51 instructions/frame-pixel**), whereas all three Watch pages size `mpv` to the player box (floored to a multiple of 16 at **848×476**, 44% of 720p pixels, **~1.6 MB/frame** RGBA), retiring **53.88–54.29 instructions/frame-pixel** at **1.40–1.42 IPC**. The apps spend ~850–950 M extra cycles, most likely copying, uploading, and presenting frames (an inference, as no stall counters were collected).

### GPU engine busy cycles (Intel i915 PMU)

[MEDIA: .cache/viz/out/GPUStill.png · System-wide i915 render and video-decode busy cycles during GPU-subsurface playback: all three apps converge.]

On Arrow Lake-P, `GT0` hosts render (`RCS`), copy (`BCS`), and compute (`CCS`); `GT1` hosts video decode (`VCS`). Estimated busy cycles equal `busy_ns × avg_GT_MHz / 1000` (system-wide, so they include anything else on the GPU).

- **GPU playback (10 s):** all three converged tightly. RCS **69.63** (iced) / **74.71** (GPUI) / **75.06** (Rune) Mcycles; VCS **16.19 / 9.12 / 8.70** Mcycles; BCS and CCS 0.00; RC6 sleep residency **7.75–7.82 s** out of 10 s.
- **Wheel scroll (~2.7 s, 161–163 frames at 60 fps):** GPUI logged **35.56 Mcycles** RCS (runs: 28.4, 46.7, 35.6; 0.00 VCS) vs. Rune's **68.33 Mcycles** (runs: 77.4, 68.3, 67.8; 0.00 VCS). Rune also logged 1–2 long frames per run (max 29–64 ms), while iced and GPUI had zero. iced's wheel runs 1–2 were contaminated by other system activity, source unrecorded (RCS 348.0 / 123.6, VCS 18.1 / 14.3, package 48.1 / 48.8 J); clean run 3 dropped to **38.5 Mcycles** RCS and **0.46** VCS (23.2 J).

In the earlier AC counter study, Intel RAPL measured **70–84 J** of package energy over 10 seconds at idle and **62–96 J** over 10 seconds of playback. During playback, GPU-domain energy was **1.27–1.75 J** on the software path and **1.54–1.56 J** on the GPU subsurface path.

### Subsurface, EGL vendor selection, and playback pipeline details

[MEDIA: .cache/viz/out/EGLStill.png · How nt-core picks one EGL vendor on a hybrid machine: Wayland main device → DRM driver → matching EGL vendor, aimed at skipping the other GPU's EGL vendor at startup.]

`nt-core` embeds `libmpv` into a desync child `wl_subsurface` placed below the window, clipped to the player rectangle via `wp_viewporter` (`VideoSurface::set_clip`), with `video-timing-offset=0` and every `load-*` mpv script explicitly disabled (`load-scripts=no` alone still ran 6 Lua scripts). Against `googlevideo`'s open-ended `Range: bytes=0-` throttling, bounded requests (`request_size` 10 MB, initial 1 MB) cut first frame on a 14-hour video from **16.6 s to 0.7 s**.


Two more multi-app integration notes from the build: a transitive GPUI dependency enabled `serde_json`'s `preserve_order`, altering JSON key order in GPUI alone until we canonicalized keys and re-recorded **1,145 fixtures**.

### Memory attribution and prewarm receipts

[MEDIA: docs/media/attribution-NOW-settled_pss_mib.png · Earlier NOW player attribution on software playback: standalone ntctl play accounts for 45–55% of total memory across all three apps.]

Cold Home (`NT_NO_PREWARM=1`, `libmpv` unmapped) → Warm Home (default prewarm, `libmpv` mapped throughout the idle window) adds **+54 MiB** in iced (99 → 153 MiB), **+45 MiB** in GPUI (143 → 188 MiB), and **+38 MiB** in Rune (131 → 169 MiB). Separately, two archived iced performance-gate runs report candidate medians of **112.1 ms / 162 MiB** and **209.8 ms / 126 MiB** for click-to-first-frame and Home idle memory. They are not one paired prewarm A/B, so the 98 ms and 36 MiB gaps stay unverified as a single tradeoff.

### Sizes and local upstream reports

![Stripped binaries and source lines for iced, GPUI, and Rune](../media/charts/framework-sizes.png)

#### Stripped binary

At the NOW checkpoint, not the current tree, the stripped release binaries measured 29.6 MiB for iced, 42.2 MiB for Rune, and 52.7 MiB for GPUI, next to 11.0 MiB for the shared `ntctl` player binary. Nobody has split these binaries into toolkit, `wgpu`, and `libmpv` pieces, so I cannot assign the extra megabytes to any specific layer. What is good is that all three clients still ship as single stripped binaries in the tens of megabytes, with iced and Rune landing noticeably smaller than GPUI. What is bad is that even the leanest client is more than double the 11.0 MiB shared player binary, GPUI crosses 50 MiB, and without a breakdown I still do not know where those megabytes live.

When I ship a larger binary, I am making a practical trade-off rather than hitting an automatic failure. A few dozen megabytes rarely matter on a modern desktop disk, and binary size alone does not tell me that an app will start slower or consume more RAM once it runs. What is good is that packing an app into one self-contained binary keeps packaging simple, and a larger file does not automatically mean worse runtime performance. What is bad is that every extra megabyte adds download weight, slows down updates on poor connections, and inflates release artifacts and storage overhead every time I cut a build.

Next, I would profile the stripped and unstripped binaries on the current tree by section and symbol so I can split the footprint across the UI toolkit, `wgpu`, `libmpv`, and the rest of the app, and I would check compressed archive sizes too. What is good is that a real breakdown would replace guesswork with concrete attribution and show me which layer is actually worth trimming. What is bad is that tracking binary size adds ongoing tooling work, and even a clean megabyte split would not prove which framework runs faster, uses less memory, or handles an app better, nor would it separate fixed toolkit overhead from implementation choices I made in NativeTube.

#### Source lines

At the NOW checkpoint, not the current tree, app Rust source lines grew from 3,762 at first delivery to 13,518 for iced, from 3,045 to 12,653 for GPUI, and from 2,508 to 10,631 for Rune. The size ordering stayed the same from first delivery to the NOW checkpoint, and I have not audited the full line totals to explain why one codebase ended up longer than another. What is good is that all three clients began as compact prototypes under 4,000 lines of Rust, and Rune stayed the shortest app through the NOW checkpoint. What is bad is that turning rough prototypes into fuller clients pushed every app past 10,000 lines, with iced ending up the longest codebase and nearly 3,000 lines separating the shortest and longest apps.

Living with a shorter or longer app codebase is a practical maintenance trade-off rather than a simple scoreboard. In NativeTube, GPUI's component library made layered chrome shorter to write, while Rune stayed the shortest app overall and still needed manual theming and patched crates. What is good is that fewer lines of app code give me less surface area to read, search, and refactor inside the repository, and using a component library can keep tricky layered chrome shorter to write. What is bad is that a shorter app can still leave me maintaining manual theming and patched crates, while a longer codebase leaves me with more Rust code to audit, test, and update whenever the app changes.

A raw line count does not prove how fast an app runs, how readable the code feels, how often it breaks, or how quickly I can ship the next feature. Next, I would break down the current tree into separate counts for application logic, layout and styling, tests, comments, and workaround code, and I would track how many lines change when adding the same feature or fixing the same bug across all three clients. What is good is that categorized counts and per-change diffs would show where code actually accumulates and how much churn real work requires. What is bad is that finer code accounting adds ongoing measurement overhead, and even a detailed breakdown still would not prove runtime performance, bug rate, or which toolkit fits another project.

| Metric (NOW) | iced | Rune | GPUI |
|---|---:|---:|---:|
| Stripped release binary | 29.6 MiB | 42.2 MiB | 52.7 MiB |
| App Rust source lines (first delivery) | 13,518 (3,762) | 10,631 (2,508) | 12,653 (3,045) |

(`ntctl` stripped binary: **11.0 MiB**.)

[MEDIA: .cache/viz/out/UpstreamStill.png · Framework bugs we found (written up, not yet filed): the seven local reports in docs/upstream/, three each for iced and GPUI and one for Rune.]

I wrote up **7 local upstream bug reports** in `docs/upstream/` (not yet filed upstream):

- **iced (3):** `HighPerformance` GPU default (fixed on `master` `98bd48fe`), zero-width `row!` child resetting sibling focus (0.14.2), missing `unfocus()` helper (0.14.0). Zero patches needed.
- **GPUI (3 + Linux gap):** Wayland dropping `wl_pointer.axis_stop` (~30-line vendored patch), private `hide_cursor_until_mouse_moves`, re-entrant `dispatch_keystroke` panic (`entity_map.rs:192`), plus `paint_surface` being macOS-only.
- **Rune (1 + git pins):** wrapped/truncated `LiveText` release abort (`flatten.rs:258`), alongside `[patch.crates-io]` forks for `winit`/`wgpu-hal`.

### Methods, warm audit, sanity checks, and limitations

The matched laptop rerun used **6 rotated rounds**. It completed 106 of 108 attempts, with two GPUI first-frame timeouts at `NT_PREWARM=off`. The clients used the same saved fixtures and muted 720p30 clip in an isolated Podman Sway container with the Intel render node, a four-CPU quota, and AC power. Warm statistics use medians and min–max ranges of valid rounds 2–6.

The earlier laptop benchmark metrics in this appendix are medians of **n = 3** runs (round-robin across apps for timings; back to back per app for counters) on one 16-CPU Arrow Lake-P laptop running Hyprland (1280×800, scale 1, off-screen `NT-BENCH` output), driven by `NT_AUTOPILOT` against frozen fixtures (index `8e94547e…`) and one muted 1280×720 30 fps H.264 clip (`a9766ffa…`), `NT_NO_MPRIS=1`, autoplay off. Timing milestones and `perf` counters ran on **AC (`balance_performance`)**; all 39 resource/PSS runs ran on **battery (`power`)**. Never compare raw numbers across those two power regimes. Bare-shell figures are 8 runs, and the VA-API figure is a single measurement.

**Warm-switch audit:** Per-run local-clip switch times (command → `playback_started` render/paint hook) in the earlier benchmark were **35.5 / 37.0 / 32.5 ms** (iced), **43.1 / 44.8 / 42.2 ms** (GPUI), and **54.0 / 50.5 / 30.1 ms** (Rune) on the laptop. Because `NT_VIDEO_OVERRIDE` bypasses `Player::prepare_next`, these runs bypass prepared-stream click-to-frame. Earlier live-network laptop warm timings (`nt-core` and Helium) were outside this warm audit and are omitted above.

**Sanity checks:** All **39,265** readable process samples passed `PSS ≤ RSS`; **135** native open→frame marker pairs passed frame-later-than-open; all **152** hybrid PMU splits summed cleanly; a pinned synthetic steady workload scaled **1.988×** in instructions from 1 to 2 CPU seconds (14.81 B → 29.44 B); peak-to-peak repeat spread was ≤0.47% for laptop playback instructions/s, ≤0.63% for laptop scroll instructions/s (one notable timing outlier: laptop iced Home run 1 took 1,003 ms vs. 207/209 ms). HiDPI scaling, 4K VP9/AV1 playback, X11, Windows, and macOS benchmarks remain unmeasured.

---

## Sources and Methods

1. **Binding fact-check, power regimes, per-PMU IPC proof, NOW line/crate counts, per-run GPU wheel checks, the 848×476 render size, and the incident breakdown:** `docs/blog/takes/review.md`
2. **Normalized CPU (cores busy and whole-machine share), per-unit instruction rates, warm-switch audit, and sanity checks:** `docs/media/normalized.md` and `.cache/media/out/normalized.json`
3. **Laptop NOW timings (window, Home, open → frame, local-clip switch):** `docs/media/README.md` milestone table, backed by `.cache/media/out/final/metrics.json`
4. **Laptop Cold/Warm Home, playback and tour PSS, playback CPU, `ntctl` attribution:** `docs/media/README.md` final tables, backed by `.cache/media/out/resources/resources.json` and `.cache/media/out/resources/attribution.json` (battery runs)
5. **Laptop CPU instructions and cycles, i915 GPU busy cycles, RAPL energy:** `docs/media/README.md` counter tables, backed by `.cache/media/out/counters/counters.json` (AC runs; per-run wheel values in `.cache/media/out/counters/*/wheel/*/`)
6. **Stability scores and NOW frame checks:** `.cache/media/out/stability/stability.json`; **incident catalog (43, by area and kind):** `.cache/media/out/hiccups.json`
7. **Matched rerun (prewarm policies, first-frame timeouts, timing ranges, memory, and per-window counters):** `docs/media/fair.md`
8. **Capture and clip receipts:** `.cache/viz/out/sources.json` and `docs/blog/x-clips.json`
9. **First-build cost and time, bounded-range 16.6 s → 0.7 s, mpv script settings, serde `preserve_order` and 1,145 fixtures, macOS text:** `docs/blog/coordinator-notes.md` (shells also in `bench/results/shells.json`)
10. **Dirty details and framework mechanics:** `docs/upstream/*.md` (7 reports), `apps/gpui/NOTES.md` (heatmap ~20 lines, hole ~50 lines), `apps/iced/NOTES.md` (Clamp, 1×1 badges, ~38 MiB EGL cost, surface prewarm), `apps/rune/NOTES.md` (GPU-switch stall, 2.6 s black hole, 453–474 MiB plateau)
11. **Archived iced performance-gate runs (candidate medians 209.8 ms / 126 MiB and 112.1 ms / 162 MiB, not one paired prewarm A/B; wheel CPU ratios; idle CPU):** `.cache/perf/out/compare-isDkA304/summary.md` and `.cache/perf/out/compare-F70v7wbg/summary.md`
12. **VA-API 1,129 → 79 ms, usage-cap pauses, zero lint allows:** `.cache/orchestrate/native-tube/ledger.tsv` (verified in `docs/blog/takes/review.md`)
13. **Mechanism claims:** `core/src/video_surface.rs` (desync subsurface placed below the window, `wp_viewporter`, `set_clip`), `core/src/player.rs` (mpv options), `apps/rune/src/view.rs` (`tx.live_only()`), `apps/iced/src/scroller.rs` (`with_translation`), `apps/iced/src/main.rs` (the two `WGPU_*` variables)
