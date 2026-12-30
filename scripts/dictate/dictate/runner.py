"""Short, local foreground control loop for the browser runner. No network calls."""

import re
import time

from .config import ROOT
from .hyprland import active, signature
from .runtime import check, log, run


def requested(text):
    return bool(
        re.fullmatch(
            r"(?:speel|play|start|kan je|kun je)(?: nu| even| eens| een potje| voor mij)* subway\s*surfers?(?: voor mij| for me| automatisch| spelen)*",
            " ".join(text.lower().split()).strip(" .!?"),
        )
    )


def game_window(window):
    return bool(
        window.get("address")
        and re.search(
            r"firefox|qutebrowser|chromium|chrome|brave|zen-browser",
            window.get("class", ""),
            re.I,
        )
        and re.search(r"subway\s*surfers?", window.get("title", ""), re.I)
    )


def observe(window):
    x, y = window["at"]
    width, height = window["size"]
    # Most web versions center a portrait playfield in a landscape window.
    crop = min(width, round(height * 0.78))
    x += (width - crop) // 2
    ppm = run(
        "grim",
        "-s",
        str(min(1, 240 / height)),
        "-t",
        "ppm",
        "-g",
        f"{x},{y} {crop}x{height}",
        "-",
    )
    header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", ppm)
    if not header:
        raise ValueError("Invalid PPM frame")
    w, h = map(int, header.groups())
    pixels = ppm[header.end() :]
    if len(pixels) != 3 * w * h:
        raise ValueError("Incomplete PPM frame")
    return pixels, w, h


def obstacle(frame, lane):
    """Estimate barrier stripes and train fronts above the player's feet."""
    pixels, w, h = frame
    red = white = glass = metal = total = 0
    for row in range(int(0.46 * h), int(0.65 * h), 2):
        # Sample a narrowing trapezoid along each track.
        center = w // 2 + round(lane * (row - 0.30 * h) * 0.64)
        radius = max(2, round((row - 0.30 * h) * 0.16))
        for col in range(max(0, center - radius), min(w, center + radius), 2):
            pos = (row * w + col) * 3
            r, g, b = pixels[pos : pos + 3]
            total += 1
            red += r > 155 and g < 110 and b < 105 and r > 1.65 * g
            white += min(r, g, b) > 184 and max(r, g, b) - min(r, g, b) < 56
            glass += b > r + 15 and b >= g and r < 85 and g < 120
            metal += 110 < r < 230 and max(r, g, b) - min(r, g, b) < 30
    n = max(1, total)
    if red / n > 0.08 and white / n > 0.05:
        return "barrier"
    if glass / n > 0.15 and (metal + white) / n > 0.20:
        return "train"
    return "clear"


def decide(frame, lane):
    hazard = obstacle(frame, lane)
    if hazard == "clear":
        return None
    if hazard == "barrier":
        return "Up"
    for step, key in ((-1, "Left"), (1, "Right")):
        if abs(lane + step) <= 1 and obstacle(frame, lane + step) == "clear":
            return key
    return None


def play(seconds=60):
    window = active()
    if not game_window(window):
        return "Open Subway Surfers in je browser, klik in het spel en zeg opnieuw: speel Subway Surfers."
    start = time.monotonic()
    last_motion = start
    ready = start
    previous = None
    lane = frames = inputs = 0
    reason = "Tijd verstreken."
    while time.monotonic() - start < seconds:
        check()
        tick = time.monotonic()
        current = active()
        if not game_window(current) or signature(current) != signature(window):
            reason = "Spelvenster gewijzigd."
            break
        frame = observe(window)
        frames += 1
        now = time.monotonic()
        sample = frame[0][len(frame[0]) // 2 :: 117]
        if (
            previous is not None
            and sum(abs(a - b) > 22 for a, b in zip(previous, sample))
            > len(sample) * 0.05
        ):
            last_motion = now
        previous = sample
        if now - last_motion > 3:
            reason = "Geen beweging meer in het spel."
            break
        key = decide(frame, lane) if now >= ready and now - last_motion < 0.5 else None
        if key:
            check()
            current = active()
            if not game_window(current) or signature(current) != signature(window):
                reason = "Spelvenster gewijzigd."
                break
            run(ROOT / "tools-1/bin/wtype", "-k", key)
            inputs += 1
            lane += {"Left": -1, "Right": 1, "Up": 0}[key]
            ready = now + (0.55 if key == "Up" else 0.30)
        time.sleep(max(0, 0.060 - (time.monotonic() - tick)))
    log(
        f"runner frames={frames} inputs={inputs} seconds={time.monotonic() - start:.2f}"
    )
    return f"{reason} {inputs} stuuracties uitgevoerd."
