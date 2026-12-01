# What the agents got wrong

Claude Opus wrote all three first builds, each in under an hour. GPT Sol did most of the later fixing and benchmarking, and Gemini Neon reviewed and helped write. Everything after the first build took ~three weeks of on-and-off sessions.

## Bugs in our code, the agents' fault

Most of these come from Opus's first builds.

- **"It just crashed."** GPUI hard-crashed: *cannot update PlayerView while it is already being updated*. Opus hid the cursor by sending a fake keystroke from inside an update. Fixed by pushing the work to the next tick (`Window::defer`). iced's design wouldn't even let you write that.
- **Hovering the seek bar showed... nothing.** Until the mouse moved again (GPUI).
- **Clicking a recommendation in Rune did... nothing.** A scroll guard swallowed clicks while the list was still easing. Now the row just opens.
- **Cmd+Q didn't quit.** In any of the three. A friend found it.
- **Thumbnails looked low-res.** Fetched at a fixed size. Now they match the screen.
- **"I can't access my PC."** The agents' test tool parked my real cursor on an invisible screen. Tests now run on isolated screens with a virtual mouse.
- **Lint errors silenced with `#[allow]`** (Rust's `eslint-disable`). I said no. Every one is fixed in code now.
- **Our early Mac builds showed no text in GPUI and dots in iced.** Only Rune was readable. Zed runs GPUI on Macs every day, so that's on our build, not GPUI.
- **A browser benchmark measured a sleeping tab.** Opus, the same model that researched the post, timed YouTube in a background tab running at ~1 fps. Redone with real mouse-wheel input.

## Real framework and platform issues we hit

- **GPUI on Linux lost its bold fonts.** The variable Roboto face lost its weights, so the app now bundles separate static font files.
- **GPUI's touchpad momentum never kicked in.** Its Linux window layer dropped the "fingers lifted" event (`axis_stop`) that starts it. We patched it locally.
- **iced dropped focus when the widget tree changed shape.** Showing the search icon changed a sibling's width from zero. `row!` skips zero-width children, which shifted the input's position, and focus followed position. The icon now lives in an overlay. iced also has no public way to clear focus.
- **Rune hit a release assertion** when a live-updating text label was also asked to wrap or truncate. The live text now sits in a fixed box with a fade.
- **Rune paced itself to 60 Hz on Linux, until an update fixed it.** On the laptop's 165 Hz panel the desktop answered Rune's frame callback within ~4 ms, but Rune waited ~13 ms more before drawing. Rune's newer commit that enables loop-only frames on Linux brought that wait down to ~2 ms, and it now keeps up with the panel. [Trace, before and after](../media/wayland-frame-pacing.json)

![Recorded frontend incidents per framework](../media/charts/framework-bugs.png)

The chart counts recorded frontend incidents, mostly agent mistakes in our code. It's a count, not a ranking. Local write-ups of the framework issues are in [docs/upstream](../upstream/).

## For framework maintainers: a better agent experience

More and more apps get built with agents, so making a framework easy for an agent to get right may be one of the fastest paths to happier users. What would have saved us the most:

- **Errors that name the fix.** GPUI's re-entrancy panic happens at runtime. If the message suggested `Window::defer` or `cx.defer`, an agent could fix it in one try instead of guessing.
- **Public APIs for what agents otherwise fake.** The GPUI crash started because there was no public way to hide the cursor, so the agent sent a fake keystroke. iced has no public way to clear focus.
- **Documented identity rules.** iced's focus loss comes from position-based widget identity. A one-line warning in the focus docs, or a stable widget ID, would have saved hours.
- **Built-in ways to look and replay.** Rune's headless screenshots, tree dumps and input replay let an agent see what it broke. Every toolkit could ship something like that.
- **Agent-readable docs.** A short `AGENTS.md` or `llms.txt` covering threading rules, re-entrancy and the platform caveats above.
- **Linux parity.** Rune's frame pacing (since fixed) and GPUI's font weights and touchpad momentum all behaved differently on Linux than on macOS.
