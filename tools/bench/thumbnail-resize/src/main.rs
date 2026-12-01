use fast_image_resize as fr;
use image::{DynamicImage, imageops::FilterType};
use std::time::Instant;

fn current(bytes: &[u8], w: u32) -> Vec<u8> {
    let mut img = image::load_from_memory(bytes).unwrap();
    let crop_h = img.width() * 9 / 16;
    img = img.crop_imm(0, (img.height() - crop_h) / 2, img.width(), crop_h);
    let h = img.height() * w / img.width();
    let filter = if img.width() >= w * 2 {
        FilterType::Lanczos3
    } else {
        FilterType::Triangle
    };
    img.resize_exact(w, h, filter).into_rgba8().into_raw()
}
fn decode_only(bytes: &[u8]) -> DynamicImage {
    image::load_from_memory(bytes).unwrap()
}
fn no_resize(bytes: &[u8]) -> Vec<u8> {
    let img = image::load_from_memory(bytes).unwrap();
    let crop_h = img.width() * 9 / 16;
    img.crop_imm(0, (img.height() - crop_h) / 2, img.width(), crop_h)
        .into_rgba8()
        .into_raw()
}
fn fast(bytes: &[u8], w: u32, r: &mut fr::Resizer) -> Vec<u8> {
    let img = image::load_from_memory(bytes).unwrap().into_rgba8();
    let crop_h = img.width() * 9 / 16;
    let top = (img.height() - crop_h) / 2;
    let h = crop_h * w / img.width();
    let mut dst = fr::images::Image::new(w, h, fr::PixelType::U8x4);
    let opts = fr::ResizeOptions::new()
        .crop(0.0, top as f64, img.width() as f64, crop_h as f64)
        .resize_alg(fr::ResizeAlg::Convolution(fr::FilterType::Bilinear));
    r.resize(&img, &mut dst, &opts).unwrap();
    dst.into_vec()
}
fn main() {
    let files: Vec<Vec<u8>> = std::fs::read_dir(std::env::args().nth(1).unwrap())
        .unwrap()
        .map(|e| std::fs::read(e.unwrap().path()).unwrap())
        .collect();
    let reps = 5;
    let mut r = fr::Resizer::new();
    let time = |name: &str, f: &mut dyn FnMut(&[u8]) -> usize| {
        let mut sink = 0;
        let t = Instant::now();
        for _ in 0..reps {
            for b in &files {
                sink += f(b);
            }
        }
        println!(
            "{name:34} {:.2} ms per thumbnail (sink {sink})",
            t.elapsed().as_secs_f64() * 1e3 / (reps * files.len()) as f64
        );
    };
    time("decode only (480x360 JPEG)", &mut |b| {
        decode_only(b).width() as usize
    });
    time("current: crop + resize 384 (image)", &mut |b| {
        current(b, 384).len()
    });
    time("crop, no resize (GPU scales)", &mut |b| no_resize(b).len());
    time("crop + resize 384 (fast_image_resize)", &mut |b| {
        fast(b, 384, &mut r).len()
    });
}
