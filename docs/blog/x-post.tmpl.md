# Which Rust UI Is Best? I Rebuilt YouTube Three Times.

<!-- Template. Numbers come from docs/media/article-numbers.json via tools/media/article_numbers.py --render. Edit words here, never numbers. -->

[BANNER: banner-domains.png]

Discord's Rust rewrite got me curious about GPUI, the UI framework from the Zed team. Which made me wonder about the others. iced? Rune, the new one from anomaly? Which Rust UI should you actually reach for?

Reading comparisons only gets you so far. I wanted to feel the difference.

I'm also the biggest YouTube fan I know. So I rebuilt YouTube in Rust. Three times. One app per framework, all sharing one Rust core for networking, caching, scroll physics and playback.

Then I opened the first build and tried the search box. I clicked. The search icon appeared. The input lost focus.

Great start.

[MEDIA: chromium-power-note.mp4]
Caption: iced, GPUI, Rune and YouTube in Chromium doing the same scroll, search, first play and related video. Chromium's scroll was filmed outside the laptop's performance mode, and the Rust apps fetched stream details on hover.

Quick ground rules: AI agents did most of the typing. It's a barely stable personal experiment, not a product, not meant for daily use, and not affiliated with Google or YouTube. Code: [github.com/Priyansh4444/native-tube](https://github.com/Priyansh4444/native-tube)

## So... which one is fastest?

Here's my laptop's real 165 Hz screen, with the same saved feed and video for every app so the network can't pick a winner.

[MEDIA: real-screen.png]
Caption: {{runs.n_max}} repeat launches per app on the 165 Hz screen. Mint is the best median, or a tie: a median inside the best app's spread. Memory is real RAM used (PSS).

No runaway winner. Rune got to Home first. iced used the least memory and was the only one to keep up with the screen while scrolling. Opening a video was a dead heat. GPUI came last on startup and memory, and part of that is on me: our GPUI app asks for Home late and moves every card itself while scrolling. More on both below.

Chromium, on live YouTube, took ~{{chromium.window_mapped}} ms to show a window and ~{{chromium.first_contentful_paint}} ms to paint the page. It's a yardstick, not a racer: it runs the whole YouTube web app over the real network, which is vastly more work than reading a saved feed.

## Wait, why is GPUI slow to start?

[MEDIA: startup-gantt.png]
Caption: Every stage from launch to a drawn Home. The native apps ran on the same laptop's private 60 Hz test screen with a fixed 96 ms network delay, which the purple bar includes. Chromium is on its own scale with live YouTube.

It's a lot like a web page loading. iced and Rune fire the Home request almost immediately, while their window is still getting ready. Our GPUI app fires it from the window callback, after GPU setup. That part is our code, not GPUI's, and it's the first thing I'd move. The ~{{startup.feed_to_home_ms.gpui}} ms GPUI then spends drawing Home is the real open question. iced and Rune need ~{{startup.feed_to_home_ms.iced}} ms.

Chromium does more before it even navigates: it starts a browser process, a GPU process and a page renderer, and it loads a profile.

## How do they even draw a frame?

Here's how I understand it. I'm not a senior engineer, so take this as a web developer's mental model, not gospel.

Every UI does three jobs: **View** (what's on screen), **Layout** (where it goes) and **Draw** (pixels). The interesting part is how much each one redoes when you scroll a little.

[MEDIA: FrameworkUpdates-explainer.mp4]
Caption: One YouTube scroll traced through iced, GPUI and Rune: what each one rebuilds, lays out and draws.

If you come from the web, like me:

- **iced feels like React.** Every event becomes a message, state updates, and the UI description gets rebuilt. For small scrolls our scroller skips that and slides the existing cards, like a CSS transform.
- **GPUI feels like a store with explicit subscriptions.** You call `notify()` on the thing that changed, and only views that read it rerun. Our page view moved every card itself, so every scroll tick reran View and Layout. That's our design, not a GPUI limit.
- **Rune feels like Solid.** The scroll offset is a live value bound straight to the feed's position, like a signal wired to a style. Small scrolls skip View and Layout.

[MEDIA: scroll-budget.png]
Caption: Each app's slowest frames against the 6.1 ms a 165 Hz screen allows. The thin bar is one traced frame cycle: who is waiting, the desktop or the app.

Here's the surprise. Rune's frames take ~{{real.scroll_cpu_ms_per_frame.rune|1}} ms of CPU, under the 6.1 ms budget, yet it draws only ~{{real.refreshes_hit_pct.rune|0}}% of the screen's refreshes. I traced it: the desktop is ready for Rune's next frame in ~{{pacing.desktop_ms.rune|0}} ms, and then Rune waits ~{{pacing.wait_ms.rune|0}} ms more, landing on a steady 60 Hz rhythm. Rune's frame-rate controls are documented as macOS-only, so on Linux something in its frame scheduling settles at 60. If you work on Rune, that's my number one question.

## The player was the bigger win

My first version had the player write every video frame into memory, and each app copied those pixels to the GPU while drawing its UI. Then I gave the player its own video layer that the desktop composites under the controls, and let it decode straight on the GPU. The app stopped redrawing for every video frame.

[MEDIA: FramePathStill.png]
Caption: Two paths for the same video frame.

Together, in the repeated playback tests, those two changes cut CPU work per video frame by 16–19× in all three apps. The framework barely mattered next to them.

Booting the player early (prewarm) is a trade. It costs ~{{prewarm.idle_cost_mib.min}}–{{prewarm.idle_cost_mib.max}} MiB of memory sitting on Home, and it saves ~{{prewarm.first_frame_saved_ms.min}}–{{prewarm.first_frame_saved_ms.max}} ms on the first click.

## How much can I change with an agent?

Styling is where the frameworks felt the most different.

GPUI was the easiest to steer. Ask the agent for a floating control or to move the seek preview, and it usually just worked, thanks to built-in text inputs, sliders and loading placeholders. iced fought back: adding that search icon shifted the component tree and killed focus, so the icon now lives in an overlay. Still, Rune is the one I'm betting on for agents. Binding the scrollbar thumb straight to a value felt clean, and Rune Kit plus Playwright-style screenshots and input replay built into the toolkit means an agent can see what it just broke.

## What the agents got wrong

Claude Opus wrote all three first builds in under an hour each. GPT Sol did most of the later fixing and benchmarking, and Gemini Neon reviewed and helped write. Everything after the first build took ~three weeks of on-and-off sessions.

Bugs in our code, the agents' fault. Most come from Opus's first builds:

- **"It just crashed."** GPUI hard-crashed: *cannot update PlayerView while it is already being updated*. Opus hid the cursor by sending a fake keystroke from inside an update. Fixed by pushing the work to the next tick. iced's design wouldn't even let you write that.
- **Hovering the seek bar showed... nothing.** Until the mouse moved again (GPUI).
- **Clicking a recommendation in Rune did... nothing.** A scroll guard swallowed clicks while the list was still easing. Now the row just opens.
- **Cmd+Q didn't quit.** In any of the three. A friend found it.
- **Thumbnails looked low-res.** Fetched at a fixed size. Now they match the screen.
- **"I can't access my PC."** The agents' test tool parked my real cursor on an invisible screen. Tests now run on isolated screens with a virtual mouse.
- **Lint errors silenced with `#[allow]`** (Rust's `eslint-disable`). I said no. Every one is fixed in code now.
- **Our early Mac builds showed no text in GPUI and dots in iced.** Only Rune was readable. Zed runs GPUI on Macs every day, so that's on our build, not GPUI.
- **A browser benchmark measured a sleeping tab.** Opus, the same model that researched this post, timed YouTube in a background tab running at ~1 fps. Redone with real mouse-wheel input.

Real framework and platform issues we hit:

- **GPUI on Linux lost its bold fonts.** The app now bundles separate font files.
- **GPUI's touchpad momentum never kicked in.** Its Linux window layer dropped the "fingers lifted" event that starts it. We patched it locally.

[MEDIA: framework-bugs.png]
Caption: Recorded frontend incidents per framework, mostly agent mistakes in our code. A count, not a ranking.

## Would I even read this post next time?

Probably not.

Next time I'd ask an agent to build the one screen I care about in two toolkits and let me poke at both. Maybe it skips the feed entirely and just queues the two talks I wanted.

That's the part I love about this era. A dumb idea like "rebuild YouTube three times" fits into a few weeks of evenings now. Agents make the dream project possible, and you learn from everything they get wrong.

I could be wrong about some of this. A lot of the code, the measurements and even the analysis went through agents. If you spot a mistake, or you know why Rune waits between frames, please tell me.

Want the details? Point your agent at the implementation notes and the numbers file in the repo: [NativeTube on GitHub](https://github.com/Priyansh4444/native-tube)

Which one would you build with?
