"""Overlay actual View, Layout, and Draw renderer traces on timestamped compositor captures."""

from bisect import bisect_left, bisect_right
import csv
from itertools import accumulate
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageChops, ImageDraw, ImageStat

from render import APPS, COLORS, DRAW, ENCODE, FFMPEG, FPS, HEIGHT, LANES, MUTED, NAMES, WIDTH
from render import canvas, label, panel


CAPTURE_SIZE = (640, 400)
CAPTURE_BYTES = CAPTURE_SIZE[0] * CAPTURE_SIZE[1] * 3
LEAD = .15
DURATION = 6.0
SLOWDOWN = 4
VIEW = "#ffb547"     # Yellow: View rebuilt
LAYOUT = "#b98cff"   # Purple: Layout ran
# DRAW = "#4fe3b0"   # Green:  Draw ran (imported from render.py)
PULSE_NS = 38_000_000
DRAW_PULSE_NS = 110_000_000
FEED_TOP = 57
CARD_COLUMNS = ((48, 236), (244, 432), (440, 628))
CARD_HEIGHT = 157
REFERENCE_ROWS = ((92, 174), (89, 174), (147, 174))


class Capture:
    def __init__(self, folder):
        with (folder / "frames.csv").open() as source:
            self.times = [int(row[2]) for row in csv.reader(source) if row[0] == "frame"]
        self.pixels = (folder / "frames.rgb").read_bytes()
        if len(self.pixels) != len(self.times) * CAPTURE_BYTES:
            raise ValueError(f"Incomplete capture: {folder}")
        self.wheel = int((folder / "wheel-ns").read_text())
        self.events = {"view": [], "page_view": [], "chips_view": [], "layout": [], "draw": []}
        for line in (folder / "app.log").read_text().splitlines():
            if line.startswith("NT_UPDATE "):
                _, stage, stamp = line.split()
                if stage in self.events:
                    self.events[stage].append(int(stamp))
        self.view = sorted(self.events["view"] + self.events["page_view"])
        self.layout = sorted(self.events["layout"])
        self.draw = sorted(self.events["draw"])
        self.onset = self.wheel
        self.start = self.onset - int(LEAD * 1e9)
        end = self.start + int(DURATION / SLOWDOWN * 1e9)
        if not self.times[0] <= self.start < end <= self.times[-1]:
            raise ValueError(f"Capture does not cover the wheel-aligned clip: {folder}")
        if not any(self.onset <= timestamp <= end for timestamp in self.draw):
            raise ValueError(f"No draw activity after wheel: {folder}")
        anchor_t = self.onset
        self.view_start = bisect_right(self.view, anchor_t)
        self.layout_start = bisect_right(self.layout, anchor_t)
        self.draw_start = bisect_right(self.draw, anchor_t)
        self.chips_start = bisect_right(self.events["chips_view"], anchor_t)

    def frame_index(self, time):
        clock = self.start + int(time / SLOWDOWN * 1e9)
        idx = bisect_right(self.times, clock) - 1
        return clock, max(0, min(idx, len(self.times) - 1))

    def screen(self, index):
        start = index * CAPTURE_BYTES
        return Image.frombytes("RGB", CAPTURE_SIZE, self.pixels[start:start + CAPTURE_BYTES])

    def frame(self, time):
        clock, index = self.frame_index(time)
        rendered = self.times[index]
        view_count = bisect_right(self.view, rendered)
        layout_count = bisect_right(self.layout, rendered)
        draw_count = bisect_right(self.draw, rendered)
        view_age = (clock - self.view[view_count - 1]) if view_count > self.view_start else 1e9
        layout_age = (clock - self.layout[layout_count - 1]) if layout_count > self.layout_start else 1e9
        draw_age = 1e9
        if draw_count > self.draw_start:
            painted = min(bisect_left(self.times, self.draw[draw_count - 1]), len(self.times) - 1)
            draw_age = clock - self.times[painted]
        chips = bisect_right(self.events["chips_view"], rendered) - self.chips_start
        return (
            index,
            max(0, view_count - self.view_start),
            max(0, layout_count - self.layout_start),
            max(0, draw_count - self.draw_start),
            max(0, chips),
            view_age,
            layout_age,
            draw_age,
            clock >= self.onset,
        )


class CardTracker:
    """Follow the visible card grid by registering adjacent captured frames."""

    def __init__(self, capture, row_geometry):
        self.capture = capture
        self.row_top, self.row_spacing = row_geometry
        self.first_index = capture.frame_index(0)[1]
        last_index = capture.frame_index(DURATION)[1]
        self.offsets = [0]
        previous = self.feed(self.first_index)
        for index in range(self.first_index + 1, last_index + 1):
            current = self.feed(index)
            target = current.crop((0, 82, current.width, 350))
            # Input moves downward. Allow small reverse motions, including rounding.
            shifts = range(-4, 51)
            shift = min(shifts, key=lambda dy: ImageStat.Stat(ImageChops.difference(
                previous.crop((0, 82 + dy, previous.width, 350 + dy)), target
            )).mean[0] + abs(dy) * .02)
            self.offsets.append(self.offsets[-1] + shift)
            previous = current
        self.progress = list(accumulate(self.offsets, max))

    def time_at_distance(self, distance):
        """Map displayed displacement to the original capture's event clock."""
        upper = bisect_left(self.progress, distance)
        if upper == 0:
            return LEAD * SLOWDOWN
        before, after = self.progress[upper - 1:upper + 1]
        nearest = upper - 1 if distance - before < after - distance else upper
        stamp = self.capture.times[self.first_index + nearest]
        return (stamp - self.capture.start + 1) * SLOWDOWN / 1e9

    def feed(self, index):
        return self.capture.screen(index).convert("L").resize((128, 400)).crop((13, 0, 126, 400))

    def rows(self, index):
        offset = self.offsets[index - self.first_index]
        first = (self.row_top - offset - FEED_TOP) % self.row_spacing + FEED_TOP - self.row_spacing
        return range(first, CAPTURE_SIZE[1], self.row_spacing)


def highlight_cards(screen, rows, viewed, laid_out, drawn, is_gpui=False):
    """Draw distinct concentric View (Yellow), Layout (Purple), and Draw (Green) outlines on cards."""
    overlay = Image.new("RGBA", screen.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    scale = 352 / 640  # 0.55

    # On GPUI, subtly outline the fixed Home topic bar in cool slate to show it stays cached (0 builds)
    if is_gpui and (viewed or laid_out or drawn):
        bar_box = (round(48 * scale), round(34 * scale), round(628 * scale), round(54 * scale))
        draw.rounded_rectangle(bar_box, radius=4, outline=(120, 140, 165, 190), width=1)

    for top in rows:
        for left, right in CARD_COLUMNS:
            y0 = max(top, FEED_TOP)
            y1 = min(top + CARD_HEIGHT, 398)
            box = (round(left * scale), round(y0 * scale), round(right * scale), round(y1 * scale))
            if box[3] - box[1] < 10:
                continue
            # Subtle inner fill when Draw runs so cards visibly glow green on repaint
            if drawn:
                draw.rounded_rectangle(box, radius=4, fill=(79, 227, 176, 30))
            inset = 0
            if viewed:
                b = (box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset)
                draw.rounded_rectangle(b, radius=5, outline=(255, 181, 71, 255), width=3)
                inset += 3
            if laid_out:
                b = (box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset)
                if b[2] > b[0] + 6 and b[3] > b[1] + 6:
                    draw.rounded_rectangle(b, radius=4, outline=(185, 140, 255, 255), width=2)
                    inset += 2
            if drawn:
                b = (box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset)
                if b[2] > b[0] + 6 and b[3] > b[1] + 6:
                    draw.rounded_rectangle(b, radius=3, outline=(79, 227, 176, 255), width=2)

    composited = Image.alpha_composite(screen.convert("RGBA"), overlay)
    return composited.convert("RGB")


def make_frame(trackers, time, distance):
    image, draw = canvas(
        "View, Layout & Draw on a real scroll",
        "Separate captures · matched scroll distance and display pace",
    )
    for tracker, x, app, name, color in zip(trackers, LANES, APPS, NAMES, COLORS, strict=True):
        panel(draw, x, 146, 442)
        label(draw, x + 20, 162, name, 36, color, True)
        lead = LEAD * SLOWDOWN
        motion_end = DURATION - .45
        progress = min(1, max(0, (time - lead) / (motion_end - lead)))
        sample_time = tracker.time_at_distance(distance * progress) if time >= lead else time
        index, views, layouts, draws, chips, v_age, l_age, d_age, active = tracker.capture.frame(sample_time)
        viewed = v_age < PULSE_NS
        laid_out = l_age < PULSE_NS
        drawn = d_age < DRAW_PULSE_NS
        if active and time < motion_end:
            label(draw, x + 370 - 115, 174, "Scrolling", 19, color, True)
        screen = tracker.capture.screen(index).resize((352, 220), Image.Resampling.LANCZOS)
        if viewed or laid_out or drawn:
            screen = highlight_cards(screen, tracker.rows(index), viewed, laid_out, drawn, is_gpui=(app == "gpui"))
        image.paste(screen, (x + 19, 214))

        # Crisp 3-column View / Layout / Draw counters
        cols = (
            ("View", views, VIEW, viewed, x + 20),
            ("Layout", layouts, LAYOUT, laid_out, x + 146),
            ("Draw", draws, DRAW, drawn, x + 276),
        )
        for tag, count, accent, lit, cx in cols:
            label(draw, cx, 452, tag, 18, accent if lit else MUTED, True)
            label(draw, cx, 476, f"{count:02d}", 30, accent if lit else "#E0E0E0", True)

        # Scope / retention note per app
        if app == "gpui":
            label(draw, x + 20, 526, f"Feed PageView + Taffy · Topic bar: {chips}", 17, MUTED)
        elif app == "iced":
            label(draw, x + 20, 526, "Custom scroller shifts retained rows", 17, MUTED)
        else:
            label(draw, x + 20, 526, "Live offset · layout on structural commits", 17, MUTED)

    # Persistent 3-color legend at bottom
    legend = (
        (38, VIEW, "View rebuilt"),
        (278, LAYOUT, "Layout ran"),
        (498, DRAW, "Draw ran"),
    )
    for lx, col, txt in legend:
        draw.rounded_rectangle((lx, 616, lx + 20, 636), radius=5, fill=col)
        label(draw, lx + 30, 611, txt, 23, col, True)

    label(
        draw, 38, 654,
        "Measured View, Layout & Draw hooks (iced Scroller::layout, GPUI Taffy, forked Rune relayout); card outlines show feed scope.",
        18, MUTED,
    )
    return image


def render(folder, output):
    trackers = [CardTracker(Capture(folder / app), rows)
                for app, rows in zip(APPS, REFERENCE_ROWS, strict=True)]
    distance = min(tracker.progress[-1] for tracker in trackers)
    if distance <= 0:
        raise ValueError("Captures have no common scroll distance")
    args = [*FFMPEG, "-f", "rawvideo", "-pixel_format", "rgb24",
            "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS), "-i", "pipe:0",
            *ENCODE, "-movflags", "+faststart", str(output)]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin:
            for frame in range(round(DURATION * FPS)):
                encoder.stdin.write(make_frame(trackers, frame / FPS, distance).tobytes())
        if encoder.wait():
            raise subprocess.CalledProcessError(encoder.returncode, args)


if __name__ == "__main__":
    render(Path(sys.argv[1]), Path(sys.argv[2]))
