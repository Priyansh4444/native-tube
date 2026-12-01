#!/usr/bin/env python3
"""Copy up to 60 fixture bodies that are 480x360 JPEGs (YouTube hqdefault) into a folder."""
import struct
import sys
from pathlib import Path


def jpeg_size(b):
    i = 2
    while i < len(b) - 9:
        if b[i] != 0xFF:
            i += 1
            continue
        if b[i + 1] in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", b[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    return None


src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
n = 0
for f in sorted(src.iterdir()):
    b = f.read_bytes()
    k = b.find(b"\xff\xd8\xff")
    if 0 <= k <= 4096 and jpeg_size(b[k:]) == (480, 360):
        (out / f"{n:03}.jpg").write_bytes(b[k:])
        n += 1
        if n >= 60:
            break
print(n, "thumbnails")
