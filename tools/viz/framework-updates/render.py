"""Render the framework update explainer from the matched scroll recordings."""

from functools import lru_cache
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageColor, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[3]
CAPTURES = ROOT / ".cache/viz/scroll-capture"
OUTPUT = ROOT / ".cache/viz/out/FrameworkUpdates-Retained.mp4"
WIDTH, HEIGHT = 1280, 720
COLORS = ("#4fd1ff", "#ffb547", "#b98cff")
INK, MUTED, DRAW = "#f5f5f5", "#ababab", "#4fe3b0"
FPS = 60
WIDTH_OF_LANE = 390
LANES = (36, 445, 854)
APPS = ("iced", "gpui", "rune")
NAMES = ("iced", "GPUI", "Rune")
FFMPEG = ("ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y")
ENCODE = ("-an", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
          "-crf", "18", "-pix_fmt", "yuv420p")


@lru_cache
def font(size, bold):
    face = ImageFont.truetype(ROOT / "assets/fonts/GoogleSans-Variable.ttf", size)
    face.set_variation_by_axes([18, 700 if bold else 400, 0])
    return face


def label(draw, x, y, value, size, color=INK, bold=False):
    draw.text((x, y), value, font=font(size, bold), fill=color, anchor="lt")


def canvas(title, detail):
    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)
    label(draw, 36, 36, title, 48, bold=True)
    label(draw, 38, 99, detail, 23, MUTED)
    return image, draw


def panel(draw, x, y, height):
    draw.rounded_rectangle((x, y, x + WIDTH_OF_LANE, y + height),
                           radius=14, fill="#0d0d0d", outline="#303030", width=2)


def mix(background, foreground, level):
    return tuple(round(base + (accent - base) * level) for base, accent in
                 zip(ImageColor.getrgb(background), ImageColor.getrgb(foreground), strict=True))


def flow_box(draw, x, top, bottom, accent, active):
    draw.rounded_rectangle((x + 18, top, x + 372, bottom), radius=9,
                           fill=mix("#171717", accent, .12 if active else 0),
                           outline=accent if active else "#363636", width=2)


def connector(draw, x, top, bottom, progress, accent):
    center = x + 195
    draw.line((center, top, center, bottom), fill="#505050", width=2)
    draw.line((center - 5, bottom - 6, center, bottom, center + 5, bottom - 6),
              fill="#626262", width=2)
    if 0 <= progress <= 1:
        y = top + (bottom - top) * progress
        draw.ellipse((center - 7, y - 7, center + 7, y + 7),
                     fill=mix("#0d0d0d", accent, .28))
        draw.ellipse((center - 4, y - 4, center + 4, y + 4), fill=accent)


def diagram(crosses_edge, t):
    title, detail = (
        ("When a new row enters", "Cross the mounted band. The incoming row needs layout before it can draw.")
        if crosses_edge else
        ("One wheel event, three update paths", "Scroll inside the band. The same rows stay mounted.")
    )
    image, draw = canvas(title, detail)
    states = ("Widget state", "Retained entities", "Retained nodes")
    models = ("Elm-style messages", "Explicit invalidation", "Reactive Live bindings")
    routes = (
        ("Request redraw", "cx.notify() → render()", "tx.live_only() → Draw"),
        ("Message → update → view", "cx.notify() → render()", "Structural view commit"),
    )
    route_details = (
        ("Translate existing boxes.", "Taffy computes card boxes.", "Draw samples the bound offset."),
        ("Build and lay out new rows.", "Lay out the new card elements.", "Commit and lay out new nodes."),
    )
    initial, target = (16, 53) if crosses_edge else (0, 16)
    offset = target if t >= 1.42 else initial
    kind = int(crosses_edge)
    for i, (x, name, color) in enumerate(zip(LANES, NAMES, COLORS, strict=True)):
        panel(draw, x, 146, 488)
        label(draw, x + 20, 163, name, 35, color, True)
        label(draw, x + 21, 206, models[i], 20, MUTED)
        flow_box(draw, x, 237, 285, INK, .35 <= t < 1.42)
        label(draw, x + 33, 248, f"Scroll +{target - initial} px", 22, bold=True)
        connector(draw, x, 285, 313, (t - .68) / .74, color)

        flow_box(draw, x, 313, 394, color, 1.42 <= t < 2.45)
        label(draw, x + 33, 325, states[i], 23, bold=True)
        label(draw, x + 33, 357, f"Feed offset  ·  {offset} px", 21, color)
        connector(draw, x, 394, 422, (t - 1.75) / .70, DRAW)

        all_stages = crosses_edge or i == 1
        draw_at = 4.15 if all_stages else 2.45
        flow_box(draw, x, 422, 504, DRAW, 2.45 <= t < draw_at + .85)
        label(draw, x + 33, 435, routes[kind][i] if t >= 2.45 else "Waiting for state",
              22, INK if t >= 2.45 else MUTED, True)
        if t >= 2.45:
            label(draw, x + 33, 465, route_details[kind][i], 19, MUTED)
        stages = (("View", 2.45, "#ffb547"), ("Layout", 3.30, "#b98cff"), ("Draw", draw_at, DRAW))
        for phase, (caption, start, accent) in enumerate(stages):
            runs = all_stages or phase == 2
            left = x + 20 + phase * 119
            shown = runs and t >= start
            active = runs and start <= t < start + .85
            draw.rounded_rectangle((left, 516, left + 109, 558), radius=7,
                                   fill=mix("#171717", accent, .83 if active else .14 if shown else 0),
                                   outline=accent if shown else "#343434")
            label(draw, left + 11, 525, caption, 20, "#000000" if active else accent if shown else MUTED, True)

        remounted = crosses_edge and t >= 2.45
        for j, row in enumerate((2, 3, 4) if remounted else (1, 2, 3)):
            left = x + 20 + j * 119
            entering = row == 4
            arrival = min(1, (t - 2.45) / .44) if entering else 1
            top = 575 + round((1 - arrival) * 12)
            if draw_at <= t < draw_at + .85:
                line = DRAW
            elif all_stages and 3.30 <= t < 4.15:
                line = "#b98cff"
            elif all_stages and 2.45 <= t < 3.30:
                line = "#ffb547"
            else:
                line = "#343434"
            draw.rounded_rectangle((left, top, left + 109, top + 36), radius=6,
                                   fill=mix("#171717", line, .16), outline=line, width=2)
            row_text = f"Row {row:02d}"
            if entering:
                row_text += " · new"
            label(draw, left + 11, top + 9, row_text, 16, INK)
    footer = ("An incoming row needs View, Layout and Draw in all three clients." if crosses_edge
              else "GPUI keeps entity identity while render() can produce fresh elements.")
    label(draw, 38, 663, footer, 22, MUTED)
    return image


def render_diagram(clip, crosses_edge, duration):
    args = [*FFMPEG, "-f", "rawvideo", "-pixel_format", "rgb24",
            "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS), "-i", "pipe:0",
            *ENCODE, str(clip)]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin:
            for frame in range(round(duration * FPS)):
                encoder.stdin.write(diagram(crosses_edge, frame / FPS).tobytes())
        if encoder.wait():
            raise subprocess.CalledProcessError(encoder.returncode, args)


def footage_card():
    image, draw = canvas("Same scroll, different CPU work",
                         "Updated frameworks (Nov 28) · medians from n = 10 warm laptop runs")
    src = ROOT / "docs/media/local-ten-updated.json"
    if not src.is_file():
        src = ROOT / "docs/media/local-ten-results.json"
    data = json.loads(src.read_text())["summary"]
    for app, name, color, x in zip(APPS, NAMES, COLORS, LANES, strict=True):
        panel(draw, x, 151, 469)
        label(draw, x + 18, 168, name, 37, color, True)
        instructions = data[app]["wheel_instructions_per_frame"]["median"] / 1e6
        fps = data[app]["wheel_fps"]["median"]
        label(draw, x + 18, 469, f"{instructions:.2f}M", 46, color, True)
        label(draw, x + 18, 526, "CPU instructions per drawn frame", 21, MUTED)
        label(draw, x + 18, 565, f"{fps:.1f} app draws/s", 23, bold=True)
    label(draw, 38, 655, "Matched saved feed · 27 wheel notches · 60 Hz output", 22, MUTED)
    return image


def render(intro=None, output=OUTPUT):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nt-retained-") as scratch:
        work = Path(scratch)
        clips = [intro.resolve()] if intro is not None else []
        for crosses_edge in (False, True):
            clip = work / f"diagram-{int(crosses_edge)}.mp4"
            render_diagram(clip, crosses_edge, duration=6.1)
            clips.append(clip)

        png = work / "footage.png"
        clip = work / "footage.mp4"
        footage_card().save(png)
        args = ["-loop", "1", "-framerate", "60", "-i", str(png)]
        filters = []
        previous = "0:v"
        for i, (app, x) in enumerate(zip(APPS, LANES, strict=True), start=1):
            starts = {"iced": "3.16", "gpui": "3.48", "rune": "3.43"}
            args += ["-ss", starts[app], "-t", "2.983", "-i", str(CAPTURES / f"{app}-scroll.mkv")]
            filters.append(f"[{i}:v]fps=60,scale=352:220,setsar=1,format=yuv420p[video{i}]")
            filters.append(f"[{previous}][video{i}]overlay={x + 19}:225:eof_action=repeat[base{i}]")
            previous = f"base{i}"
        subprocess.run([*FFMPEG, "-filter_complex_threads", "2", *args, "-filter_complex",
                        ";".join(filters), "-map", f"[{previous}]", "-t", "5", *ENCODE, str(clip)],
                       check=True)
        clips.append(clip)
        concat = work / "clips.txt"
        concat.write_text("".join(f"file '{clip}'\n" for clip in clips))
        rendered = work / output.name
        subprocess.run([*FFMPEG, "-f", "concat", "-safe", "0", "-i", str(concat),
                        "-c", "copy", "-movflags", "+faststart", str(rendered)], check=True)
        shutil.copyfile(rendered, output)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intro", type=Path, help="Native renderer trace clip to open with")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    render(args.intro, args.output)
