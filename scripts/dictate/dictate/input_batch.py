"""Validate and replay a bounded sequence of inputs against one observed window."""

import json
import math
import time

from .config import ROOT
from .runtime import run

MAX_ACTIONS = 12
MAX_POINTER_SAMPLES = 180
KEYS = [
    "Escape",
    "Tab",
    "Shift+Tab",
    "Return",
    "Left",
    "Right",
    "Up",
    "Down",
    "Home",
    "End",
    "Page_Up",
    "Page_Down",
    "Ctrl+f",
    "Ctrl+l",
    "Ctrl+a",
    "Ctrl+k",
    "Ctrl+t",
    "Ctrl+Tab",
    "Ctrl+Shift+Tab",
]
FINAL_KEYS = {
    "Escape",
    "Return",
    "Ctrl+t",
    "Ctrl+Tab",
    "Ctrl+Shift+Tab",
    "Page_Up",
    "Page_Down",
}
FIELDS = {
    "click": {"x", "y"},
    "double_click": {"x", "y"},
    "stroke": {"points"},
    "press": {"key"},
    "type_text": {"text"},
}
COORD = {"type": "integer", "minimum": 0, "maximum": 1000}
BATCH_SCHEMA = {
    "type": "array",
    "minItems": 1,
    "maxItems": MAX_ACTIONS,
    "items": {
        "type": "object",
        "required": ["op"],
        "additionalProperties": False,
        "properties": {
            "op": {"type": "string", "enum": list(FIELDS)},
            "x": COORD,
            "y": COORD,
            "points": {
                "type": "array",
                "minItems": 2,
                "maxItems": 24,
                "description": "Ordered stroke vertices. Left button stays down from first to last point.",
                "items": {
                    "type": "object",
                    "properties": {"x": COORD, "y": COORD},
                    "required": ["x", "y"],
                    "additionalProperties": False,
                },
            },
            "key": {"type": "string", "enum": KEYS},
            "text": {"type": "string", "minLength": 1, "maxLength": 400},
        },
    },
}


def point(value):
    return (
        isinstance(value, dict)
        and value.keys() == {"x", "y"}
        and all(type(n) is int and 0 <= n <= 1000 for n in value.values())
    )


def validate(actions):
    if not isinstance(actions, list) or not 1 <= len(actions) <= MAX_ACTIONS:
        raise ValueError("Invalid batch length")
    for i, action in enumerate(actions):
        if not isinstance(action, dict):
            raise ValueError("Invalid input action")
        op = action.get("op")
        if (
            not isinstance(op, str)
            or op not in FIELDS
            or action.keys() != FIELDS[op] | {"op"}
        ):
            raise ValueError("Incorrect fields for action")
        if op in ("click", "double_click") and not point(
            {k: action[k] for k in ("x", "y")}
        ):
            raise ValueError("Invalid click position")
        if op == "stroke":
            points = action["points"]
            if (
                not isinstance(points, list)
                or not 2 <= len(points) <= 24
                or not all(map(point, points))
            ):
                raise ValueError("Invalid stroke points")
        if op == "press":
            if action["key"] not in KEYS or (
                action["key"] in FINAL_KEYS and i != len(actions) - 1
            ):
                raise ValueError("This key is disallowed or must end the batch")
        if op == "type_text":
            text = action["text"]
            if (
                not isinstance(text, str)
                or not 1 <= len(text) <= 400
                or not text.isprintable()
            ):
                raise ValueError("Expected single-line plain text")


def screen_point(window, p):
    return tuple(
        a + round((b - 1) * p[k] / 1000)
        for a, b, k in zip(window["at"], window["size"], "xy")
    )


def interpolate(points):
    # Keep every corner and space intermediate events roughly 16 logical pixels apart.
    segments = [math.dist(a, b) for a, b in zip(points, points[1:])]
    spacing = max(16, sum(segments) / (MAX_POINTER_SAMPLES - len(points)))
    path = [points[0]]
    for a, b, length in zip(points, points[1:], segments):
        steps = max(1, math.ceil(length / spacing))
        for i in range(1, steps + 1):
            path.append(tuple(round(p + (q - p) * i / steps) for p, q in zip(a, b)))
    return path


def monitor_bounds(window):
    monitors = json.loads(run("hyprctl", "monitors", "-j"))
    boxes = []
    for mon in monitors:
        if mon.get("dpmsStatus") is False or mon.get("disabled"):
            continue
        w, h = mon["width"], mon["height"]
        if mon["transform"] % 2:
            w, h = h, w
        x, y = mon["x"], mon["y"]
        boxes.append((x, y, x + round(w / mon["scale"]), y + round(h / mon["scale"])))
    x, y = window["at"]
    w, h = window["size"]
    if not any(a <= x and b <= y and x + w <= c and y + h <= d for a, b, c, d in boxes):
        raise ValueError("Pointer batch needs a window fully on one display")
    return (
        min(r[0] for r in boxes),
        min(r[1] for r in boxes),
        max(r[2] for r in boxes),
        max(r[3] for r in boxes),
    )


def pointer(window, action, bounds):
    op = action["op"]
    points = action["points"] if op == "stroke" else [action]
    mapped = [screen_point(window, p) for p in points]
    path = interpolate(mapped)
    x0, y0, x1, y1 = bounds
    repeats = 2 if op == "double_click" else 1
    data = f"{x1 - x0} {y1 - y0} {len(path)} {repeats}\n"
    data += "".join(f"{x - x0} {y - y0}\n" for x, y in path)
    run(ROOT / "gesture/bin/dictate-pointer", data=data.encode())


def key_input(action):
    if action["op"] == "type_text":
        run(ROOT / "tools-1/bin/wtype", "-", data=action["text"].encode())
    else:
        *mods, key = action["key"].split("+")
        flags = [arg for m in mods for arg in ("-M", m.lower())]
        run(ROOT / "tools-1/bin/wtype", *flags, "-k", key)
    # Give the focused client time to process focus changes before the next input.
    time.sleep(0.035)
