# Which Rust UI Is Best? I Rebuilt YouTube Three Times.

<!-- Template. Numbers come from docs/media/article-numbers.json via tools/media/article_numbers.py --render. Edit words here, never numbers. -->

[BANNER: banner-domains.png]

Discord's Rust rewrite got me curious about GPUI, the UI framework from the Zed team. Which made me wonder about the others. iced? Rune, the new one from anomaly? Which Rust UI should you actually reach for?

Reading comparisons only gets you so far. I wanted to feel the difference.

I'm also the biggest YouTube fan I know. So I rebuilt YouTube in Rust. Three times. One app per framework, all sharing one Rust core for networking, caching, scroll physics and playback.

Then I opened the first build and tried the search box. I clicked. The search icon appeared. The input lost focus.

Great start.

[MEDIA: four-way-v2.mp4]
Caption: All four apps doing the same clicks on live YouTube in one filmed take, in slow motion. The ring marks each click, and the counter stops when that app finishes.

Quick ground rules: AI agents did most of the typing. It's a barely stable personal experiment, not a product, not meant for daily use, and not affiliated with Google or YouTube. Code: [github.com/Priyansh4444/native-tube](https://github.com/Priyansh4444/native-tube)

## How I tested

[MEDIA: test-setup.png]
Caption: One laptop, the same inputs for every app, and repeat runs summarized by their median.

Everything ran on my everyday laptop, plugged in, with nothing else running. The Rust apps all read the same saved feed and play the same clip, so the network can't pick a winner. A virtual mouse clicks and scrolls exactly the same way in every app, and each test repeats with the order rotated.

## So... which one is fastest?

Here's the main table, on the laptop's own screen.

[MEDIA: real-screen.png]
Caption: Repeat launches per app on the laptop's own screen. Mint is the best median, or a tie: a median inside the best app's spread.

No runaway winner, and each lead has a reason:

- **Rune got to Home first.** Its window was ready first, and Home followed sooner after the window than in any other app.
- **iced used the least memory.** It also has the smallest binary and the fewest dependencies, and it stays the lightest even before the player boots.
- **iced scrolled with the least CPU.** All three now stay close to the screen's refresh rate, but iced's scroller slides cards that are already laid out, so each frame is cheap.
- **Opening a video was close.** All three hand the click to the same shared player. iced and Rune tied on the first click, GPUI trailed a little, and switching videos was a three-way tie.
- **GPUI came last on startup and memory.** Part of that is on me: our GPUI app asks for Home late and moves every card itself while scrolling. More on both below.

Chromium is in the table as a yardstick, not a racer. It runs the whole YouTube web app over the real network, which is vastly more work than reading a saved feed.

## Wait, why is GPUI slow to start?

[MEDIA: startup-gantt.png]
Caption: Every stage from launch to a drawn Home, on a private test screen with the same simulated network delay for every app. Chromium is on its own scale with live YouTube.

It's a lot like a web page loading. iced and Rune fire the Home request almost immediately, while their window is still getting ready. Our GPUI app fires it from the window callback, after GPU setup. That part is our code, not GPUI's, and it's the first thing I'd move. The real open question is the long white bar: GPUI takes far longer than the others to build and draw Home once the feed is in. Its own GPU setup also got slower after I updated the framework and toolchain. That might be partly my machine, so the traces are in the repo for the GPUI team to check.

Chromium does more before it even navigates: it starts a browser process, a GPU process and a page renderer, and it loads a profile.

## How do they even draw a frame?

Here's how I understand it. I'm not a senior engineer, so take this as a web developer's mental model, not gospel.

Every UI does a few jobs: **View** (what's on screen), **Layout** (where it goes) and **Draw** (pixels). The interesting part is how much each one redoes when you scroll a little.

[MEDIA: FrameworkUpdates-explainer.mp4]
Caption: One YouTube scroll traced through iced, GPUI and Rune: what each one rebuilds, lays out and draws.

Here's what happens when you nudge the Home feed down a little, in web terms:

- **iced is Redux all the way down.** The scroll becomes an action, one reducer changes the state, and the whole window's description is rebuilt from that state, like re-rendering from the root. iced then works out what changed. Our custom scroller skips that loop for small scrolls and slides the existing cards, like a CSS transform.
- **GPUI is closer to observable stores (think MobX) where you announce changes yourself.** You flag the model that changed, and only the views watching it re-render. Our page view owned every card's position, so every scroll tick notified it and reran View and Layout for every mounted card. That's mostly our design.
- **Rune is Solid.** The scroll offset is a signal wired straight to the feed's transform. A small scroll never touches View or Layout. Only crossing into the next band of cards rebuilds anything.

[MEDIA: scroll-budget.png]
Caption: Each app's slowest frames against the screen's frame budget. The thin bar is one traced frame cycle: who is waiting, the desktop or the app.

Here's the surprise, in the faded bottom row. The version of Rune I first built against skipped most of this screen's refreshes. I traced it: the desktop was ready for the next frame almost right away, and Rune kept waiting anyway, as if it were driving a much slower screen. Then I updated Rune to its latest commit, which reworked how it schedules frames on Linux. Now it barely waits and keeps up. Young frameworks move fast. Check the date on any benchmark, including this one.

## So where does the CPU actually go?

[MEDIA: scroll-profile.png]
Caption: CPU per drawn frame while scrolling, split by what was running, sampled with a CPU profiler. The grey bar is my shared thumbnail code, not a framework.

The funniest part of this chart is the grey bar. It's not a framework. It's me.

My shared thumbnail code takes a big slice of scroll CPU in all three apps. It downloads YouTube's thumbnail, crops it and shrinks it to card size on the CPU, and the shrinking is most of that time. The bottom panel shows the same thumbnail with a SIMD resize, or letting the GPU scale it: both are far cheaper. I'm making the CPU do work a GPU does for free. It doesn't change the ranking, but it's the cheapest win in the whole project.

Past my mess, the frameworks split the way their rendering models predict:

- **iced does the least toolkit work.** Its time goes to drawing text and handing work to the GPU, and it re-prepares text every frame even when the text only moved.
- **Rune moves one transform, like a CSS translate, so most frames are nearly free.** The cost comes in bursts: whenever the scroll crosses into a new band of cards, Rune rebuilds every card around the screen. Smaller bands or reusing cards would spread it out.
- **GPUI re-renders the visible cards every scroll tick.** It redoes their style, layout and hit-testing every frame. GPUI can only reuse work for things that didn't move, and scrolled content moves every frame. That's partly my design and partly that GPUI has no cheap way to just slide a whole section.

Text shaping (turning characters into positioned letters) also shows up in iced and GPUI while scrolling. Their text library keeps only a small cache for it, and a feed mixing font weights and languages probably overflows it. That one is still a hypothesis.

## The player was the bigger win

My first version had the player write every video frame into memory, and each app copied those pixels to the GPU while drawing its UI. Then I gave the player its own video layer that the desktop composites under the controls, and let it decode straight on the GPU. The app stopped redrawing for every video frame.

[MEDIA: FramePathStill.png]
Caption: Two paths for the same video frame.

The Player rows in the table show the difference: video through the app costs several times the CPU of the player's own layer, in all three apps. The framework barely mattered next to that.

Booting the player early (prewarm) is a trade, and the same rows show it: a cold player is noticeably slower on the first click, and a prepared one costs memory while you sit on Home.

## How much can I change with an agent?

Styling is where the frameworks felt the most different.

GPUI was the easiest to steer. Ask the agent for a floating control or to move the seek preview, and it usually just worked, thanks to built-in text inputs, sliders and loading placeholders. iced fought back: adding that search icon shifted the component tree and killed focus, so the icon now lives in an overlay. Still, Rune is the one I'm betting on for agents. Binding the scrollbar thumb straight to a value felt clean, and Rune Kit plus Playwright-style screenshots and input replay built into the toolkit means an agent can see what it just broke.

## What the agents got wrong

Claude Opus wrote each first build in a single sitting. GPT Sol did most of the later fixing and benchmarking, and Gemini Neon reviewed and helped write. Everything after that took a few weeks of on-and-off sessions.

And the agents broke plenty. GPUI crashed mid-update. Fonts went missing. Clicks did nothing. Cmd+Q didn't quit. At one point their test tool hijacked my cursor. The full list, with who broke what and how it got fixed, plus the real framework bugs we hit, is in the repo: [What the agents got wrong](https://github.com/Priyansh4444/native-tube/blob/main/docs/blog/what-the-agents-got-wrong.md)

If you maintain one of these frameworks: a lot of apps are about to be written by agents. The cheapest wins we found were errors that name their own fix, public APIs for the things agents otherwise fake, and built-in headless screenshots like Rune's. The repo doc has the specifics. Please take a look.

## Would I even read this post next time?

Probably not.

Next time I'd ask an agent to build the one screen I care about in two toolkits and let me poke at both. Maybe it skips the feed entirely and just queues the two talks I wanted.

That's the part I love about this era. A dumb idea like "rebuild YouTube three times" fits into a few weeks of evenings now. Agents make the dream project possible, and you learn from everything they get wrong.

I'd still open the apps and try typing in the search box. If you want to check any of this, or point an agent at the data, it's all in the repo:

- [Every number and how it's computed](https://github.com/Priyansh4444/native-tube/blob/main/docs/media/article-numbers.md)
- [Raw receipts for every run](https://github.com/Priyansh4444/native-tube/tree/main/docs/media)
- [Implementation notes for framework authors](https://github.com/Priyansh4444/native-tube/blob/main/docs/blog/native-tube-implementation-notes.md)
- [What the agents got wrong](https://github.com/Priyansh4444/native-tube/blob/main/docs/blog/what-the-agents-got-wrong.md)
- [The rigs to rerun it all](https://github.com/Priyansh4444/native-tube/tree/main/tools/iso-test)

I'm not a senior engineer, and I could be wrong about some of this. A lot of the code, the measurements and even the analysis went through agents. If you spot a mistake, please tell me.
