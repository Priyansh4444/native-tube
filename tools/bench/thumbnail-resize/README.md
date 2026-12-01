# Thumbnail resize benchmark

`nt_core::images` decodes each Home thumbnail (YouTube's 480×360 `hqdefault`), crops it to 16:9
and resizes it 480 → 384 on the CPU before any toolkit sees it. The scroll profile
(`docs/media/scroll-profile.json`) puts that worker at 22–34% of every app's CPU while
scrolling, most of it in `image::imageops::sample::resize` and `roundf`.

This times the same steps on real 480×360 fixture thumbnails, single-threaded:

```sh
python3 tools/bench/thumbnail-resize/extract.py .cache/fixtures /tmp/thumbs   # 60 hqdefault JPEGs
cargo run --release --manifest-path tools/bench/thumbnail-resize/Cargo.toml -- /tmp/thumbs
```

Paths compared: decode only; the core's current crop + resize (`image`, Triangle filter);
crop with no resize (the GPU scales the 480-wide texture when it draws); and crop + resize with
`fast_image_resize` (SIMD bilinear). Results: `docs/media/thumbnail-resize-bench.json`.
