#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/input-event-codes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>

#include "screencopy.h"
#include "pointer.h"

enum { LEFT=0, TOP=80, WIDTH=1275, HEIGHT=640 };
static struct wl_display *display;
static struct wl_output *output;
static struct wl_seat *seat;
static struct wl_shm *shm;
static struct zwlr_screencopy_manager_v1 *copy_manager;
static struct zwlr_virtual_pointer_manager_v1 *pointer_manager;
static struct zwlr_virtual_pointer_v1 *pointer;

static void require(bool ok, const char *message) {
    if (!ok) { fprintf(stderr, "%s\n", message); exit(2); }
}
static uint64_t clock_ns(void) {
    struct timespec t;
    require(clock_gettime(CLOCK_MONOTONIC, &t) == 0, "monotonic clock");
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
static void announced(void *data, struct wl_registry *reg, uint32_t id,
                      const char *interface, uint32_t version) {
    (void)data;
    (void)version;
    if (!strcmp(interface, wl_output_interface.name)) {
        require(!output, "expected one private output");
        output = wl_registry_bind(reg, id, &wl_output_interface, 1);
    } else if (!strcmp(interface, wl_seat_interface.name)) {
        require(!seat, "expected one private seat");
        seat = wl_registry_bind(reg, id, &wl_seat_interface, 1);
    } else if (!strcmp(interface, wl_shm_interface.name)) {
        shm = wl_registry_bind(reg, id, &wl_shm_interface, 1);
    } else if (!strcmp(interface, zwlr_screencopy_manager_v1_interface.name)) {
        copy_manager = wl_registry_bind(reg, id, &zwlr_screencopy_manager_v1_interface, 1);
    } else if (!strcmp(interface, zwlr_virtual_pointer_manager_v1_interface.name)) {
        pointer_manager = wl_registry_bind(reg, id, &zwlr_virtual_pointer_manager_v1_interface, 1);
    }
}
static void removed(void *data, struct wl_registry *reg, uint32_t id) {
    (void)data; (void)reg; (void)id;
}
static const struct wl_registry_listener registry_listener = {announced, removed};

struct capture {
    uint64_t presented_ns;
    uint64_t received_ns;
    bool finished;
    bool y_inverted;
    uint32_t width, height, stride, format;
    size_t size;
    struct wl_buffer *buffer;
    unsigned char *pixels;
};
static void available(void *data, struct zwlr_screencopy_frame_v1 *frame,
                      uint32_t format, uint32_t width, uint32_t height, uint32_t stride) {
    struct capture *c = data;
    require(width == WIDTH && height == HEIGHT && stride >= WIDTH * 4, "unexpected capture geometry");
    require(format == WL_SHM_FORMAT_XRGB8888 || format == WL_SHM_FORMAT_ARGB8888 ||
            format == WL_SHM_FORMAT_XBGR8888 || format == WL_SHM_FORMAT_ABGR8888, "unsupported color format");
    c->width = width; c->height = height; c->stride = stride; c->format = format;
    if (!c->buffer) {
        c->size = (size_t)stride * height;
        int fd = memfd_create("youtube-timer", MFD_CLOEXEC);
        require(fd >= 0 && ftruncate(fd, (off_t)c->size) == 0, "allocate frame");
        c->pixels = mmap(NULL, c->size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        require(c->pixels != MAP_FAILED, "map frame");
        struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, c->size);
        c->buffer = wl_shm_pool_create_buffer(pool, 0, width, height, stride, format);
        wl_shm_pool_destroy(pool);
        close(fd);
    } else {
        require(c->size == (size_t)stride * height, "unstable capture stride");
    }
    zwlr_screencopy_frame_v1_copy(frame, c->buffer);
}
static void flags(void *data, struct zwlr_screencopy_frame_v1 *frame, uint32_t value) {
    (void)frame;
    ((struct capture *)data)->y_inverted = value & ZWLR_SCREENCOPY_FRAME_V1_FLAGS_Y_INVERT;
}
static void ready(void *data, struct zwlr_screencopy_frame_v1 *frame,
                  uint32_t high, uint32_t low, uint32_t ns) {
    (void)frame;
    struct capture *c = data;
    c->received_ns = clock_ns();
    c->presented_ns = (((uint64_t)high << 32) | low) * 1000000000 + ns;
    c->finished = true;
}
static void failed(void *data, struct zwlr_screencopy_frame_v1 *frame) {
    (void)data; (void)frame;
    require(false, "screencopy failed");
}
static const struct zwlr_screencopy_frame_v1_listener frame_listener = {
    .buffer = available, .flags = flags, .ready = ready, .failed = failed,
};

static uint64_t capture_frame(struct capture *c, size_t index, FILE *frames) {
    c->finished = false;
    struct zwlr_screencopy_frame_v1 *frame =
        zwlr_screencopy_manager_v1_capture_output_region(copy_manager, 0, output, LEFT, TOP, WIDTH, HEIGHT);
    zwlr_screencopy_frame_v1_add_listener(frame, &frame_listener, c);
    while (!c->finished) require(wl_display_dispatch(display) >= 0, "reading presentation receipt");
    zwlr_screencopy_frame_v1_destroy(frame);
    require(c->received_ns >= c->presented_ns && c->received_ns - c->presented_ns < 250000000,
            "capture and input clocks must share the monotonic domain");
    bool reverse = c->format == WL_SHM_FORMAT_XBGR8888 || c->format == WL_SHM_FORMAT_ABGR8888;
    unsigned char rgb[(WIDTH/5) * (HEIGHT/5) * 3];
    size_t i = 0;
    for (uint32_t y = 2; y < c->height; y += 5) {
        uint32_t row = c->y_inverted ? c->height - 1 - y : y;
        for (uint32_t x = 2; x < c->width; x += 5) {
            const unsigned char *pixel = c->pixels + row * c->stride + x * 4;
            rgb[i++] = pixel[reverse ? 0 : 2];
            rgb[i++] = pixel[1];
            rgb[i++] = pixel[reverse ? 2 : 0];
        }
    }
    require(i == sizeof(rgb) && fwrite(rgb, i, 1, frames) == 1, "save capture pixels");
    printf("frame,%zu,%" PRIu64 ",%" PRIu64 "\n", index, c->presented_ns, c->received_ns);
    return c->presented_ns;
}
static void flush(void) {
    require(wl_display_flush(display) >= 0, "flush Wayland input");
}
static void button(uint64_t at, uint32_t state) {
    zwlr_virtual_pointer_v1_button(pointer, at / 1000000, BTN_LEFT, state);
    zwlr_virtual_pointer_v1_frame(pointer);
}

int main(int argc, char **argv) {
    require(argc == 5, "screen-timer x y seconds raw-output");
    int x = atoi(argv[1]), y = atoi(argv[2]);
    uint64_t duration = (uint64_t)(strtod(argv[3], NULL) * 1000000000);
    require(x > 0 && x < 1280 && y > 0 && y < 800 && duration > 0, "invalid timing arguments");
    require(getenv("SWAYSOCK") && strstr(getenv("SWAYSOCK"), "/tmp/"), "private Wayland session required");
    FILE *frames = fopen(argv[4], "wb");
    require(frames != NULL, "open samples");
    setvbuf(stdout, NULL, _IOLBF, 0);
    display = wl_display_connect(NULL);
    require(display != NULL, "connect Wayland");
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &registry_listener, NULL);
    require(wl_display_roundtrip(display) >= 0 && output && seat && shm && copy_manager && pointer_manager,
            "required Wayland extensions unavailable");
    pointer = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(pointer_manager, seat);
    zwlr_virtual_pointer_v1_motion_absolute(pointer, clock_ns()/1000000, x, y, 1280, 800);
    zwlr_virtual_pointer_v1_frame(pointer);
    flush();
    // Capture initial frames and allow pointer focus to settle before the click.
    struct capture cap = {0};
    size_t index = 0;
    for (; index < 8; index++) capture_frame(&cap, index, frames);
    uint64_t start = clock_ns();
    button(start, WL_POINTER_BUTTON_STATE_PRESSED);
    button(start, WL_POINTER_BUTTON_STATE_RELEASED);
    flush();
    printf("click,%" PRIu64 ",%" PRIu64 "\n", start, clock_ns());
    do {
        capture_frame(&cap, index++, frames);
    } while (clock_ns() - start < duration);
    require(fclose(frames) == 0, "close samples");
    wl_buffer_destroy(cap.buffer);
    munmap(cap.pixels, cap.size);
    wl_display_disconnect(display);
    return 0;
}
