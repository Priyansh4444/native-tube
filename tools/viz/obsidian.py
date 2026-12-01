"""Obsidian publication artwork: bookend cards, the cover and the NativeTube demo, from archived footage."""
from functools import lru_cache
import json
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import data
import tours

WORK = data.OUT.parent / "obsidian"
FONT = data.ROOT / "assets/fonts"
CAPTION = ".cache/iso-test/out/live-KTJdkAE8/rune/caption-shown.png"
ARTICLE = "docs/blog/x-article.md"
WHITE = "#ffffff"
SECONDARY = "#999999"
RING = "#3d3d3d"
MINT = "#4FE3B0"
FPS = 60
SIZE = (1920, 1080)
WORDMARK = "NativeTube · iced vs GPUI vs Rune"
QUESTIONS = {
    "SideBySide": "Same clicks, three native apps: who gets there first?",
    "SideBySideFly": "The same clicks on a GPU-less Fly VM, next to YouTube web",
    "FirstSecondReplay": "Click to first frame, slowed down four times",
}
STEPS = {"search": "Search", "open": "First frame", "related": "Related"}


@lru_cache(maxsize=None)
def face(size, bold=False, medium=False):
    name = "GoogleSans-Bold.ttf" if bold else "GoogleSans-Medium.ttf" if medium else "GoogleSans-Regular.ttf"
    return ImageFont.truetype(str(FONT / name), size)


def ease_out(t):
    t = min(max(t, 0), 1)
    return 1 - (1 - t) ** 3


def ease_back(t):
    t = min(max(t, 0), 1)
    c = 1.70158
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def glass(image, rect, fill=18):
    """#121212 surface, 175° sheen (white 5.5% fading by 65%), 1 px rim at 8% plus a 6% top line."""
    x, y, right, bottom = (round(v) for v in rect)
    w, h = right - x, bottom - y
    if w <= 2 or h <= 2:
        return
    tile = Image.new("RGB", (w, h), (fill,) * 3)
    draw = ImageDraw.Draw(tile)
    for row in range(round(h * .65)):
        tone = round(fill + 13 * (1 - row / (h * .65)))
        draw.line((0, row, w, row), fill=(tone,) * 3)
    mask = Image.new("L", tile.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=12, fill=255)
    image.paste(tile, (x, y), mask)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((x, y, right - 1, bottom - 1), radius=12, outline="#262626", width=1)
    draw.line((x + 13, y + 1, right - 14, y + 1), fill="#333333", width=1)


def glow_text(image, xy, text, font, color, anchor="ls", strength=.45):
    """Accent text with a soft glow against the black."""
    x, y = xy
    left, top, right, bottom = font.getbbox(text, anchor=anchor)
    padding = 54
    layer = Image.new("RGBA", (right - left + 2 * padding, bottom - top + 2 * padding))
    ImageDraw.Draw(layer).text((padding - left, padding - top), text, font=font, fill=color, anchor=anchor)
    halo = layer.filter(ImageFilter.GaussianBlur(18))
    image.paste(halo, (x + left - padding, y + top - padding),
                mask=halo.getchannel("A").point(lambda a: round(a * strength)))
    ImageDraw.Draw(image).text(xy, text, font=font, fill=color, anchor=anchor)


def blend(image, alpha):
    if alpha >= 1:
        return image
    return Image.blend(Image.new("RGB", image.size, "black"), image, max(alpha, 0))


def encode_frames(output, seconds, draw):
    """Pipe PIL frames (draw(t) → Image) into an X-spec H.264 file."""
    process = subprocess.Popen([
        "nice", "-n", "19", "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-profile:v", "high",
        "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output),
    ], stdin=subprocess.PIPE)
    cache = {}
    for frame in range(round(seconds * FPS)):
        image = draw(frame / FPS, cache)
        process.stdin.write(image.convert("RGB").tobytes())
    process.stdin.close()
    if process.wait():
        raise subprocess.CalledProcessError(process.returncode, "ffmpeg")


def rails(draw, x, y, progress, width=230):
    for i, app in enumerate(data.APPS):
        grow = ease_out((progress - i * .12) / .6)
        if grow > 0:
            draw.rounded_rectangle((x + i * (width + 18), y, x + i * (width + 18) + round(width * grow), y + 10),
                                   radius=5, fill=data.APP_COLORS[app])


def intro_frame(question, t, seconds=2.0):
    image = Image.new("RGB", SIZE, "black")
    draw = ImageDraw.Draw(image)
    draw.text((160, 250), WORDMARK, font=face(40, True), fill=SECONDARY)
    rise = ease_back((t - .2) / .55)
    words = question
    font = face(96, True)
    lines, line = [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > 1580 and line:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    for i, text in enumerate(lines):
        draw.text((160, 420 + i * 118 + round(40 * (1 - rise))), text, font=font, fill=WHITE)
    rails(draw, 160, 780, (t - .35) / .8)
    fade = min(1, (seconds - t) / .3)
    return blend(image, min(fade, ease_out(t / .3)))


def outro_frame(heading, rows, caveat, t, seconds=2.5, columns=None):
    """End card on black: heading, rows of counting values (accent glow), the fastest ringed, difference badges."""
    image = Image.new("RGB", SIZE, "black")
    draw = ImageDraw.Draw(image)
    draw.text((150, 165), WORDMARK, font=face(36, True), fill=SECONDARY)
    draw.text((150, 250), heading, font=face(74, True), fill=WHITE)
    count = ease_out((t - .15) / .85)
    xs = columns or (470, 790, 1110)
    if rows and rows[0].get("names"):
        for name, color, x in zip(rows[0]["names"], rows[0]["colors"], xs, strict=False):
            draw.text((x, 420), name, font=face(42, True), fill=color)
    for r, row in enumerate(rows):
        y = 565 + r * 118
        draw.text((150, y), row["label"], font=face(50, True), fill=WHITE, anchor="ls")
        best = row.get("best")
        for i, (value, fmt, color) in enumerate(row["values"]):
            x = xs[i]
            text = fmt.format(value * count)
            glow_text(image, (x, y + 8), text, face(80, True), color, anchor="ls")
            if best == i and t > .95:
                ring = ease_back((t - .95) / .4)
                width = ImageDraw.Draw(image).textlength(fmt.format(value), font=face(80, True))
                pad = 18 + round(10 * (1 - min(ring, 1)))
                ImageDraw.Draw(image).rounded_rectangle((x - pad, y - 76 - pad // 2, x + width + pad, y + 24),
                                                        radius=12, outline=RING, width=2)
        if row.get("badge") and t > 1.0:
            pop = ease_back((t - 1.0) / .4)
            font = face(38, True)
            text = row["badge"]
            w = ImageDraw.Draw(image).textlength(text, font=font) + 44
            x0 = 1830 - 60 - w
            glass(image, (x0, y - 60 - 8 * (1 - pop), x0 + w, y + 6 - 8 * (1 - pop)), fill=26)
            d = ImageDraw.Draw(image)
            d.rounded_rectangle((x0, y - 60, x0 + w, y + 6), radius=12, outline=RING, width=2)
            d.text((x0 + 22, y - 14), text, font=font, fill=WHITE, anchor="ls")
    draw = ImageDraw.Draw(image)
    if caveat:
        draw.text((150, 905), caveat, font=face(30), fill=SECONDARY)
    return blend(image, ease_out(t / .25))


def card_clip(output, seconds, frame):
    encode_frames(output, seconds, lambda t, _cache: frame(t))


def concat(parts, output):
    listing = output.with_suffix(".txt")
    listing.write_text("".join(f"file '{part}'\n" for part in parts))
    subprocess.run([
        "nice", "-n", "19", "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing), "-filter_threads", "2",
        "-vf", "setpts=N/(60*TB)", "-r", "60", "-fps_mode", "cfr", "-an", "-c:v", "libx264", "-threads", "2",
        "-preset", "veryfast", "-profile:v", "high", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(output),
    ], check=True)


def race_rows(frozen):
    """End-card rows from the same stopped timers the tiles show; native apps only."""
    rows = []
    for step, title in STEPS.items():
        values = {app: frozen.get(step, {}).get(app) for app in data.APPS}
        if any(v is None for v in values.values()):
            continue
        best = min(data.APPS, key=values.get)
        worst = max(data.APPS, key=values.get)
        gap = round(values[worst] * 1000) - round(values[best] * 1000)
        rows.append({"label": title, "best": data.APPS.index(best),
                     "values": [(values[app] * 1000, "{:,.0f} ms", data.APP_COLORS[app]) for app in data.APPS],
                     "names": [data.NAMES[app] for app in data.APPS],
                     "colors": [data.APP_COLORS[app] for app in data.APPS],
                     "badge": f"{data.NAMES[worst]} +{gap} ms"})
    return rows


def bookend_tour(name, body, frozen, *, fly_cut, replay, web):
    """Wrap a side-by-side body in the 2 s intro and the 2.5 s per-step end card."""
    WORK.mkdir(parents=True, exist_ok=True)
    intro, outro = WORK / f"{name}-intro.mp4", WORK / f"{name}-outro.mp4"
    card_clip(intro, 2.0, lambda t: intro_frame(QUESTIONS[name], t))
    rows = race_rows({"open": frozen.get("open", {})} if replay else frozen)
    machine = "Fly VM" if fly_cut else "laptop"
    heading = f"Command to finish, per step • {machine}"
    caveat = ("Archived tours • native fixtures • YouTube web ran live outside the race"
              if web else "Archived fixture tours • one run per app • approximate clock alignment")
    card_clip(outro, 2.5, lambda t: outro_frame(heading, rows, caveat, t))
    concat([intro, body, outro], data.OUT / f"{name}.mp4")


def bezier(p0, p1, p2, p3, steps=120):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        pts.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return pts


def glow_line(image, points, color, width, blur, strength):
    layer = Image.new("RGBA", image.size)
    ImageDraw.Draw(layer).line(points, fill=color, width=width, joint="curve")
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    image.paste(layer, mask=layer.getchannel("A").point(lambda a: round(min(255, a * strength))))


def strands(image, core, starts):
    """Three glowing app strands that converge into one shared core."""
    for (x, y), app in zip(starts, data.APPS, strict=True):
        color = data.APP_COLORS[app]
        pts = bezier((x, y), (x + 520, y), (core[0] - 420, core[1]), core)
        glow_line(image, pts, color, 44, 34, .7)
        glow_line(image, pts, color, 16, 8, 1.0)
        ImageDraw.Draw(image).line(pts, fill=color, width=7, joint="curve")
    tail = [core, (image.size[0] + 10, core[1])]
    glow_line(image, tail, MINT, 30, 24, .5)
    ImageDraw.Draw(image).line(tail, fill=MINT, width=6)
    for radius, blur, strength in ((120, 50, .55), (70, 22, .8), (38, 8, 1.0)):
        layer = Image.new("RGBA", image.size)
        ImageDraw.Draw(layer).ellipse((core[0] - radius, core[1] - radius, core[0] + radius, core[1] + radius),
                                      fill=MINT)
        layer = layer.filter(ImageFilter.GaussianBlur(blur))
        image.paste(layer, mask=layer.getchannel("A").point(lambda a: round(min(255, a * strength))))
    ImageDraw.Draw(image).ellipse((core[0] - 22, core[1] - 22, core[0] + 22, core[1] + 22), fill="#E9FFF7")


def cover():
    """Draw the article title and three app strands converging into one shared core."""
    title = (data.ROOT / ARTICLE).read_text().splitlines()[0].removeprefix("# ")
    head, suffix = title.split(": ", 1)
    image = Image.new("RGB", (1600, 900), "black")
    strands(image, (1180, 650), ((-20, 480), (-20, 650), (-20, 820)))
    draw = ImageDraw.Draw(image)
    font = face(64, True)
    size = 64
    while draw.textlength(head + ":", font=font) > 1460:
        size -= 2
        font = face(size, True)
    draw.text((70, 150), head + ":", font=font, fill=WHITE, anchor="ls")
    x = 70
    big = face(112, True)
    for i, (word, app) in enumerate(zip(suffix.split(" vs. "), data.APPS, strict=True)):
        glow_text(image, (x, 290), word, big, data.APP_COLORS[app], anchor="ls", strength=.6)
        x += round(draw.textlength(word, font=big)) + 26
        if i < 2:
            draw.text((x, 290), "vs.", font=face(64, True), fill=SECONDARY, anchor="ls")
            x += round(draw.textlength("vs.", font=face(64, True))) + 26
    ImageDraw.Draw(image).text((70, 375), "One YouTube client, built three ways.",
                               font=face(36), fill="#bdbdbd", anchor="ls")
    ImageDraw.Draw(image).text((1180, 785), "one shared Rust core", font=face(30, True), fill=SECONDARY, anchor="ms")
    image.save(data.OUT / "cover.png")
    return title


def encode(args, output, duration):
    subprocess.run([
        "nice", "-n", "19", "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", "-y",
        "-filter_complex_threads", "2", *args, "-t", str(duration), "-r", "60", "-an",
        "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-profile:v", "high",
        "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output),
    ], check=True)


def demo_card(title, subtitle, t, seconds, *, kicker=WORDMARK):
    """Clean Obsidian intro/outro card in Google Sans with three colored toolkit pills."""
    image = Image.new("RGB", SIZE, "black")
    draw = ImageDraw.Draw(image)
    draw.text((160, 210), kicker, font=face(38, medium=True), fill=SECONDARY)
    rise = ease_back((t - .12) / .48)
    font = face(88, bold=True)
    lines, line = [], ""
    for word in title.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > 1580 and line:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    y = 330 + round(36 * (1 - rise))
    for i, text in enumerate(lines):
        draw.text((160, y + i * 108), text, font=font, fill=WHITE)
    sub_y = y + len(lines) * 108 + 26
    draw.text((160, sub_y), subtitle, font=face(40, medium=True), fill="#B8B8B8")
    # Three labeled toolkit pills along the bottom
    pill_y = sub_y + 110
    px = 160
    for i, app in enumerate(data.APPS):
        grow = ease_out((t - .28 - i * .10) / .45)
        if grow <= 0:
            continue
        name = data.NAMES[app]
        color = data.APP_COLORS[app]
        pw = round(draw.textlength(name, font=face(38, bold=True)) + 68)
        glass(image, (px, pill_y, px + pw, pill_y + 66), fill=20)
        d = ImageDraw.Draw(image)
        d.rounded_rectangle((px, pill_y, px + pw, pill_y + 66), radius=12, outline=color, width=2)
        d.ellipse((px + 20, pill_y + 24, px + 36, pill_y + 40), fill=color)
        d.text((px + 50, pill_y + 46), name, font=face(38, bold=True), fill=WHITE, anchor="ls")
        px += pw + 24
    fade = min(1, (seconds - t) / .28)
    return blend(image, min(fade, ease_out(t / .25)))


def feature_clip(path, start, seconds, heading, detail, *, picture=False, app=None, step_num=None, step_total=None):
    """Frame the full app cleanly with a clear feature title, plain-English subtitle, and smooth fades."""
    tag = f"{app or 'clip'}-{step_num or 0}-{start:g}s"
    clip = WORK / f"{path.stem}-{tag}.mp4"
    overlay = tours.Overlay()
    # App window lives at 1376x860 centered horizontally at x=272, y=184 (clean 16:10 native aspect)
    win_x, win_y, win_w, win_h = 272, 184, 1376, 860
    overlay.rounded(win_x - 3, win_y - 3, win_w + 6, win_h + 6, 0, seconds, "333333",
                    layer=1, outline=True, width=2)

    hx = win_x
    if app is not None:
        color = data.APP_COLORS[app]
        label_name = data.NAMES[app]
        pill_w = 136 if len(label_name) <= 4 else 156
        overlay.rounded(hx, 44, pill_w, 54, 0, seconds, color, layer=2)
        overlay.text(label_name, hx + pill_w // 2, 71, 0, seconds, size=38, color="000000", bold=True, align=5, layer=3)
        title_x = hx + pill_w + 22
    else:
        title_x = hx
    overlay.text(heading, title_x, 71, 0, seconds, size=54, color=tours.INK, bold=True, layer=3)
    overlay.text(detail, hx, 134, 0, seconds, size=40, color="CCCCCC", layer=3)

    if step_num is not None and step_total is not None:
        right = win_x + win_w
        overlay.text(f"{step_num} / {step_total}", right, 71, 0, seconds, size=38, color=tours.MUTED,
                     bold=True, align=6, layer=3)
        seg_w, seg_gap = 36, 8
        seg_x0 = right - (step_total * seg_w + (step_total - 1) * seg_gap)
        active_color = data.APP_COLORS[app] if app else "4FE3B0"
        for i in range(step_total):
            sc = active_color if i + 1 == step_num else ("555555" if i + 1 < step_num else "222222")
            overlay.rounded(seg_x0 + i * (seg_w + seg_gap), 102, seg_w, 8, 0, seconds, sc, layer=2)

    ass = clip.with_suffix(".ass")
    overlay.write(ass)
    fade_out_t = max(0.1, seconds - 0.28)
    if picture:
        input_args = ["-loop", "1", "-framerate", "60"]
        frames = round(seconds * FPS)
        video_chain = (
            f"scale=2752:1720:flags=lanczos,"
            f"zoompan=z='1+0.035*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={win_w}x{win_h}:fps={FPS},"
            f"pad=1920:1080:{win_x}:{win_y}:color=black,setsar=1,"
            f"ass={ass.relative_to(data.ROOT)}:fontsdir=assets/fonts,"
            f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out_t:.2f}:d=0.28"
        )
    else:
        input_args = ["-ss", str(start), "-threads", "2"]
        video_chain = (
            f"scale={win_w}:{win_h}:force_original_aspect_ratio=decrease:out_range=tv,"
            f"pad=1920:1080:(ow-iw)/2:{win_y}:color=black,setsar=1,"
            f"ass={ass.relative_to(data.ROOT)}:fontsdir=assets/fonts,"
            f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out_t:.2f}:d=0.28"
        )
    encode([*input_args, "-i", str(path), "-vf", video_chain], clip, seconds)
    return clip


def triptych_clip(panels, seconds, heading, detail, *, step_num=None, step_total=None):
    """Show iced, GPUI, and Rune side by side at real 60 fps, each cleanly labeled."""
    clip = WORK / "demo-triptych-60fps.mp4"
    overlay = tours.Overlay()
    pw, ph = 584, 365  # 16:10 native aspect; 3 * 584 + 2 * 24 = 1800 px centered at x=60
    gap = 24
    x0 = (SIZE[0] - (3 * pw + 2 * gap)) // 2
    top_y = 330

    overlay.text(heading, x0, 88, 0, seconds, size=56, color=tours.INK, bold=True, layer=3)
    overlay.text(detail, x0, 152, 0, seconds, size=40, color="CCCCCC", layer=3)
    if step_num is not None and step_total is not None:
        right = x0 + 3 * pw + 2 * gap
        overlay.text(f"{step_num} / {step_total}", right, 88, 0, seconds, size=38, color=tours.MUTED,
                     bold=True, align=6, layer=3)
        seg_w, seg_gap = 36, 8
        seg_x0 = right - (step_total * seg_w + (step_total - 1) * seg_gap)
        for i in range(step_total):
            sc = "4FE3B0" if i + 1 == step_num else ("555555" if i + 1 < step_num else "222222")
            overlay.rounded(seg_x0 + i * (seg_w + seg_gap), 118, seg_w, 8, 0, seconds, sc, layer=2)

    args = ["-f", "lavfi", "-i", f"color=black:s={SIZE[0]}x{SIZE[1]}:r={FPS}:d={seconds}"]
    graph = []
    current = "0:v"
    for idx, (app, path, start) in enumerate(panels, 1):
        px = x0 + (idx - 1) * (pw + gap)
        color = data.APP_COLORS[app]
        args += ["-ss", f"{start:.3f}", "-threads", "2", "-i", str(path)]
        graph.append(f"[{idx}:v]fps={FPS},scale={pw}:{ph}:flags=lanczos,setsar=1[p{idx}]")
        graph.append(f"[{current}][p{idx}]overlay={px}:{top_y}:eof_action=repeat[m{idx}]")
        current = f"m{idx}"
        # Colored header bar + label above each panel + subtle bezel around each panel
        overlay.rounded(px, top_y - 68, pw, 54, 0, seconds, "111111", layer=1, rim="2B2B2B")
        overlay.rect(px + 14, top_y - 22, pw - 28, 4, 0, seconds, color, layer=2)
        overlay.text(data.NAMES[app], px + 24, top_y - 44, 0, seconds, size=42, color=color, bold=True, layer=3)
        overlay.text("60 fps", px + pw - 22, top_y - 44, 0, seconds, size=34, color="999999", align=6, layer=3)
        overlay.rounded(px - 2, top_y - 2, pw + 4, ph + 4, 0, seconds, "333333",
                        layer=2, outline=True, width=2)

    overlay.text("Same recorded Home feed · identical 60 fps scroll gesture across all three apps",
                 SIZE[0] // 2, top_y + ph + 78, 0, seconds, size=36, color="999999", align=5, layer=3)
    ass = clip.with_suffix(".ass")
    overlay.write(ass)
    fade_out_t = max(0.1, seconds - 0.28)
    graph.append(f"[{current}]ass={ass.relative_to(data.ROOT)}:fontsdir=assets/fonts,"
                 f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out_t:.2f}:d=0.28[out]")
    subprocess.run([
        "nice", "-n", "19", "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", "-y",
        "-filter_complex_threads", "2", *args, "-filter_complex", ";".join(graph), "-map", "[out]",
        "-t", str(seconds), "-r", str(FPS), "-an",
        "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-profile:v", "high",
        "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(clip),
    ], check=True)
    return clip


def demo():
    """Show one styling detail per toolkit in the NativeTube demo."""
    WORK.mkdir(parents=True, exist_ok=True)
    scroll_dir = data.OUT.parent / "scroll-capture"
    # The captures begin with a warm-up pass down and back. Start at the
    # forward gesture after the feed has settled, with a brief stationary lead.
    scroll_starts = {"iced": 3.35, "rune": 3.62}
    intro = WORK / "demo-intro.mp4"
    outro = WORK / "demo-outro.mp4"
    card_clip(intro, 1.8, lambda t: demo_card(
        "A native YouTube desktop client, built three ways.",
        "Pure Rust + libmpv. Zero webview. Zero JavaScript.",
        t, 1.8, kicker="NativeTube · iced vs GPUI vs Rune",
    ))
    track = [
        intro,
        feature_clip(
            scroll_dir / "rune-scroll.mkv", scroll_starts["rune"], 3.0,
            "Rune · Home and scrolling",
            "Native YouTube Home grid with category chips and a steady scroll gesture.",
            step_num=1, step_total=3,
        ),
        feature_clip(
            scroll_dir / "iced-scroll.mkv", scroll_starts["iced"], 2.4,
            "iced · Cards and type",
            "The same dark palette, title treatment, and card grid.",
            step_num=2, step_total=3,
        ),
        feature_clip(
            data.ROOT / "apps/gpui/shots/parity/live-settings.png", 0, 2.8,
            "GPUI · Playback and native controls",
            "Real YouTube streams via libmpv on a Wayland GPU subsurface, with floating settings.",
            picture=True, step_num=3, step_total=3,
        ),
    ]
    card_clip(outro, 1.6, lambda t: demo_card(
        "Same features. Same Rust core.",
        "The same design spec across three native toolkits.",
        t, 1.6, kicker="NativeTube · iced vs GPUI vs Rune",
    ))
    track.append(outro)
    concat(track, data.OUT / "Demo.mp4")
    return {
        "feature captures": [
            str((scroll_dir / "iced-scroll.mkv").relative_to(data.ROOT)),
            str((scroll_dir / "rune-scroll.mkv").relative_to(data.ROOT)),
            "apps/gpui/shots/parity/live-settings.png",
        ]
    }


def scroll_clip():
    """Keep the recorder's wall-clock timing for the continuous touchpad gesture."""
    WORK.mkdir(parents=True, exist_ok=True)
    capture = data.OUT.parent / "scroll-capture"
    video = capture / "rune-scroll.mkv"
    receipt = data.read(capture / "edit.json")
    clip = feature_clip(video, receipt["start_s"], receipt["duration_s"], "Touchpad scroll",
                        "Rune · laptop · real time")
    concat([clip], data.OUT / "ScrollRealTime.mp4")
    return {"60 fps capture and edit": [str(path.relative_to(data.ROOT)) for path in
                                       (video, capture / "report.json", capture / "edit.json")]}


if __name__ == "__main__":
    print(cover())
    print(json.dumps(demo(), ensure_ascii=False))
