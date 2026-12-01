#!/usr/bin/env python3
"""Replace footnote text in an already rendered explainer video, without re-rendering it.

The explainer's footnotes sit in a dark glass pill near the bottom of the frame. For each
replacement, this finds the frames where that footnote is shown (by matching a reference frame),
measures its fade in and out, rebuilds the pill's background where the old text was, draws the
new text in the same font, and overlays the result with the same fades.

  python tools/viz/patch_footnotes.py IN.mp4 OUT.mp4 SECONDS "new text" [SECONDS "new text" ...]

SECONDS is any moment while the footnote to replace is fully visible.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONT = ImageFont.truetype(str(ROOT / "assets/fonts/GoogleSans-Regular.ttf"), 24)
BAND = (900, 990)          # rows that hold the footnote pill (1080p)
FPS = 60


def frames(video, start, seconds, crop):
    x, y, w, h = crop
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", str(video),
                          "-vf", f"crop={w}:{h}:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).astype(float)


def pill_box(video, at):
    band = frames(video, at, 1 / FPS, (0, BAND[0], 1920, BAND[1] - BAND[0]))[0].max(axis=2)
    ys, xs = np.where(band > 8)
    # even origin and size: ffmpeg rounds crops of 4:2:0 video to even numbers
    x, y = int(xs.min()) & ~1, int(BAND[0] + ys.min()) & ~1
    w, h = int(xs.max()) + 2 - x, int(BAND[0] + ys.max()) + 2 - y
    return x, y, w + (w & 1), h + (h & 1)


def span(video, at, box):
    """Seconds where the footnote is visible, and its fade-in and fade-out durations."""
    start = max(0.0, at - 8)
    f = frames(video, start, 16, box)
    ref = f[int((at - start) * FPS)]
    level = f.mean(axis=(1, 2, 3)) / ref.mean()
    same = np.abs(f - ref).mean(axis=(1, 2, 3)) < 6
    i = int((at - start) * FPS)
    a = i
    while a > 0 and (same[a - 1] or level[a - 1] > 0.02):
        a -= 1
    b = i
    while b < len(f) - 1 and (same[b + 1] or level[b + 1] > 0.02):
        b += 1
    full = [k for k in range(a, b + 1) if level[k] > 0.97]
    fade_in = (full[0] - a) / FPS if full else 0.15
    fade_out = (b - full[-1]) / FPS if full else 0.15
    return start + a / FPS, start + (b + 1) / FPS, fade_in, fade_out, ref


def rebuild(ref, text):
    h, w, _ = ref.shape
    y0, y1, x0, x1 = 6, h - 6, 14, w - 14
    band = ref[y0:y1, x0:x1]
    clear = np.vstack([band[:4], band[-4:]])[:, :, 0]
    column = np.median(clear, axis=0)
    shade = np.clip(np.median(band[:, :, 0] - column[None, :], axis=1), -4, 4)
    estimate = column[None, :] + shade[:, None]
    ink = np.abs(band[:, :, 0] - estimate) > 4
    ink = np.array(Image.fromarray((ink * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7))) > 0
    out = ref.copy()
    out[y0:y1, x0:x1] = np.where(ink[:, :, None], estimate[:, :, None].repeat(3, 2), band)
    # the old text's colour and left edge, so the new line sits where the old one did
    old = np.abs(ref[:, :, 0] - np.median(ref[:, :, 0])) > 40
    ys, xs = np.where(old)
    colour = int(np.percentile(ref[old][:, 0], 95))
    image = Image.fromarray(out.clip(0, 255).astype(np.uint8))
    top = ys.min() - (FONT.getbbox("Sg")[1])
    ImageDraw.Draw(image).text((int(xs.min()), int(top)), text, font=FONT, fill=(colour,) * 3)
    return image


def main():
    video, out = Path(sys.argv[1]), Path(sys.argv[2])
    jobs = [(float(sys.argv[k]), sys.argv[k + 1]) for k in range(3, len(sys.argv), 2)]
    with tempfile.TemporaryDirectory() as tmp:
        inputs, chain, last = [], [], "[0:v]"
        for n, (at, text) in enumerate(jobs, 1):
            box = pill_box(video, at)
            begin, end, fade_in, fade_out, ref = span(video, at, box)
            png = Path(tmp) / f"pill-{n}.png"
            rebuild(ref, text).save(png)
            print(f"{at:.1f}s: pill {box}, shown {begin:.2f}-{end:.2f}s, fades {fade_in:.2f}/{fade_out:.2f}s")
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{end + 0.1:.3f}", "-i", str(png)]
            chain.append(f"[{n}:v]format=yuv420p,fade=in:st={begin:.3f}:d={max(fade_in, 0.02):.3f},"
                         f"fade=out:st={end - fade_out:.3f}:d={max(fade_out, 0.02):.3f}[p{n}]")
            chain.append(f"{last}[p{n}]overlay={box[0]}:{box[1]}:enable='between(t,{begin:.3f},{end:.3f})':eof_action=pass[v{n}]")
            last = f"[v{n}]"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), *inputs, "-filter_complex", ";".join(chain),
                        "-map", last, "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(out)], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
