/* Replay one validated click or stroke over a single Wayland connection. */
#define _POSIX_C_SOURCE 200809L
#include <linux/input-event-codes.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>

#include "pointer-client.h"

#define MAX_POINTS 180

static volatile sig_atomic_t stopped;
static struct zwlr_virtual_pointer_manager_v1 *manager;

static void stop(int sig) { (void)sig; stopped = 1; }

static void global(void *data, struct wl_registry *registry, uint32_t name,
                   const char *interface, uint32_t version) {
    (void)data;
    if (!manager && version && !strcmp(interface, zwlr_virtual_pointer_manager_v1_interface.name))
        manager = wl_registry_bind(registry, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
}

static void removed(void *data, struct wl_registry *registry, uint32_t name) {
    (void)data; (void)registry; (void)name;
}

static const struct wl_registry_listener listener = { global, removed };

static uint32_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint32_t)((uint64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000);
}

static void pause_ms(long ms) {
    if (!stopped) nanosleep(&(struct timespec){ .tv_nsec = ms * 1000000 }, NULL);
}

int main(void) {
    unsigned width, height, count, repeats, xs[MAX_POINTS], ys[MAX_POINTS];
    if (scanf("%u %u %u %u", &width, &height, &count, &repeats) != 4 ||
        !width || !height || count < 1 || count > MAX_POINTS || repeats < 1 || repeats > 2 ||
        (repeats == 2 && count != 1)) return 2;
    for (unsigned i = 0; i < count; ++i)
        if (scanf("%u %u", &xs[i], &ys[i]) != 2 || xs[i] >= width || ys[i] >= height) return 2;

    struct sigaction action = { .sa_handler = stop };
    sigemptyset(&action.sa_mask);
    sigaction(SIGTERM, &action, NULL);
    sigaction(SIGINT, &action, NULL);

    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 1;
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &listener, NULL);
    if (wl_display_roundtrip(display) < 0 || !manager || stopped) {
        wl_display_disconnect(display);
        return 1;
    }
    struct zwlr_virtual_pointer_v1 *pointer =
        zwlr_virtual_pointer_manager_v1_create_virtual_pointer(manager, NULL);
    zwlr_virtual_pointer_v1_motion_absolute(pointer, now_ms(), xs[0], ys[0], width, height);
    zwlr_virtual_pointer_v1_frame(pointer);
    int ok = wl_display_roundtrip(display) >= 0;
    for (unsigned click = 0; ok && !stopped && click < repeats; ++click) {
        zwlr_virtual_pointer_v1_button(pointer, now_ms(), BTN_LEFT, WL_POINTER_BUTTON_STATE_PRESSED);
        zwlr_virtual_pointer_v1_frame(pointer);
        ok = wl_display_flush(display) >= 0;
        for (unsigned i = 1; ok && !stopped && i < count; ++i) {
            pause_ms(10);
            if (stopped) break;
            zwlr_virtual_pointer_v1_motion_absolute(pointer, now_ms(), xs[i], ys[i], width, height);
            zwlr_virtual_pointer_v1_frame(pointer);
            ok = wl_display_flush(display) >= 0;
        }
        pause_ms(18);
        zwlr_virtual_pointer_v1_button(pointer, now_ms(), BTN_LEFT, WL_POINTER_BUTTON_STATE_RELEASED);
        zwlr_virtual_pointer_v1_frame(pointer);
        if (wl_display_flush(display) < 0) ok = 0;
        if (click + 1 < repeats) pause_ms(60);
    }
    zwlr_virtual_pointer_v1_destroy(pointer);
    if (stopped) wl_display_flush(display);
    else if (wl_display_roundtrip(display) < 0) ok = 0;
    wl_display_disconnect(display);
    return stopped ? 130 : (ok ? 0 : 1);
}
