import base64
import json
import re
import subprocess as sp
import time
from difflib import SequenceMatcher

from . import actions, input_batch
from .apps import catalog, key
from .browser import QUTE, is_qute, qute_command
from .config import ROOT
from .hyprland import (
    active,
    clients,
    dispatch,
    foreground,
    signature,
    state,
    tiled_launch,
    window,
    workspace,
)
from .runtime import check, run


def protected_window(w):
    return re.search(
        "kitty|alacritty|ghostty|wezterm|terminal|foot|keepass|bitwarden|1password",
        w["class"],
        re.I,
    )


class Desktop:
    def layout(self):
        try:
            focused = active()
            ws = workspace()
            tiles = []
            for addr, w in clients().items():
                if w["workspace"]["id"] != ws or w.get("hidden"):
                    continue
                tiles.append(
                    {
                        "app": w["class"][:64],
                        "focused": addr == focused.get("address"),
                        "xywh": w["at"] + w["size"],
                        "floating": bool(w.get("floating")),
                        "fullscreen": bool(w.get("fullscreen")),
                        "grouped": bool(w.get("grouped")),
                    }
                )
            if self.frame and self.frame != signature(focused):
                self.frame = None
            return {
                "workspace": ws,
                "windows": tiles,
                "current_capture": bool(self.frame),
            }
        except (OSError, sp.SubprocessError, ValueError, KeyError, TypeError):
            self.frame = None
            return {"layout": "unavailable; use foreground"}

    def __init__(self):
        self.frame = None
        self.image = None
        self.hint_frame = None
        self.fallback = None

    def browser(self, action, value):
        w = active()
        if not is_qute(w):
            return {"error": "Qutebrowser is not focused. Inspect foreground first."}
        if action == "qute_hint":
            if self.hint_frame != signature(w):
                return {"error": "Request fresh hints first."}
            cmd = "hint-follow " + value
        else:
            cmd = QUTE[value]
        self.hint_frame = self.frame = self.fallback = None
        check()
        qute_command(cmd)
        if signature(active()) != signature(w):
            return {"error": "Browser focus changed; inspect foreground."}
        hints = action == "qute" and value.endswith("hints")
        result = self.capture(
            delay=0.20 if hints else 0.35, expected=w["address"], hints=hints
        )
        if action == "qute" and value.endswith("hints") and self.frame == signature(w):
            self.hint_frame = self.frame
            result["next"] = (
                "Read visible badges, then follow_hint. If no badge matches, use Escape before fallback."
            )
        return result

    def capture(self, delay=0.20, expected=None, hints=False):
        time.sleep(delay)
        w = active()
        if not w.get("address"):
            return {"error": "No focused window"}
        if expected and expected != w["address"]:
            return {"error": "Window changed. Check foreground."}
        x, y = w["at"]
        width, height = w["size"]
        if width < 10 or height < 10:
            raise ValueError
        scale = min(1, (1920 if hints else 1280) / max(width, height))
        jpeg = run(
            "grim",
            "-s",
            str(scale),
            "-t",
            "jpeg",
            "-q",
            "90" if hints else "78",
            "-g",
            f"{x},{y} {width}x{height}",
            "-",
        )
        if not jpeg.startswith(b"\xff\xd8") or signature(active()) != signature(w):
            raise RuntimeError
        self.frame = signature(w)
        self.image = base64.b64encode(jpeg).decode("ascii")
        return {
            "app": w["class"],
            "image": "attached",
            "coordinates": "normalized 0-1000",
        }

    def interact(self, name, args):
        w = active()
        if not self.frame or self.frame != signature(w):
            return {"error": "Take a fresh screenshot first"}
        if is_qute(w):
            if name == "scroll":
                return self.browser("qute", args["direction"])
            if (
                name == "click"
                and self.hint_frame != self.frame
                and self.fallback != self.frame
            ):
                return self.browser("qute", "hints")
            if self.hint_frame == self.frame and not (
                name == "press" and args["key"] == "Escape"
            ):
                return {
                    "error": "Use follow_hint for the visible badge or Escape if none matches."
                }
            self.fallback = self.frame if self.hint_frame == self.frame else None
        self.hint_frame = None
        self.frame = None
        if protected_window(w):
            return {"error": "Protected window: manual input required"}
        if name == "click":
            x, y = [
                a + round((b - 1) * args[k] / 1000)
                for a, b, k in zip(w["at"], w["size"], "xy")
            ]
            dispatch(f"cursor.move({{x={x},y={y}}})")
            time.sleep(0.08)
            cursor = json.loads(run("hyprctl", "cursorpos", "-j"))
            if (
                abs(cursor["x"] - x) > 2
                or abs(cursor["y"] - y) > 2
                or signature(active()) != signature(w)
            ):
                return {"error": "Pointer or focus changed, click cancelled"}
            check()
            run(ROOT / "pointer/bin/wlrctl", "pointer", "click")
        elif name == "type_text":
            if not args["text"].isprintable():
                raise ValueError
            run(ROOT / "tools-1/bin/wtype", "-", data=args["text"].encode())
        else:
            chord = (
                args["key"]
                if name == "press"
                else ("Page_Up" if args["direction"] == "up" else "Page_Down")
            )
            *mods, key = chord.split("+")
            flags = [arg for m in mods for arg in ("-M", m.lower())]
            run(ROOT / "tools-1/bin/wtype", *flags, "-k", key)
        return self.capture(
            delay=0.12 if name == "type_text" else 0.28, expected=w["address"]
        )

    def batch(self, sequence):
        input_batch.validate(sequence)
        w = active()
        expected = signature(w)
        if not self.frame or self.frame != expected:
            return {"error": "Take a fresh screenshot before batching inputs"}
        if protected_window(w):
            return {"error": "Protected window: manual input required"}
        pointer_ops = {"click", "double_click", "stroke"}
        has_pointer = any(a["op"] in pointer_ops for a in sequence)
        if is_qute(w) and (
            self.hint_frame == self.frame
            or (has_pointer and self.fallback != self.frame)
        ):
            return {
                "error": "Use Qutebrowser hints first, or Escape after observing that no hint matches"
            }
        bounds = input_batch.monitor_bounds(w) if has_pointer else None
        self.frame = self.hint_frame = self.fallback = None
        done = 0
        for action in sequence:
            check()
            if signature(active()) != expected:
                return {
                    "error": "Window changed; remaining inputs were not sent",
                    "completed": done,
                }
            try:
                if action["op"] in pointer_ops:
                    input_batch.pointer(w, action, bounds)
                else:
                    input_batch.key_input(action)
            except (OSError, sp.SubprocessError):
                return {
                    "error": "Input failed; remaining inputs were not sent",
                    "completed": done,
                }
            done += 1
        check()
        return {**self.capture(expected=w["address"]), "completed": done}

    def invoke(self, name, args):
        if name == "foreground":
            return state()
        if name == "screenshot":
            return self.capture(hints=self.hint_frame is not None)
        if name == "input_batch":
            return self.batch(args["actions"])
        if name in ("click", "type_text", "press", "scroll"):
            return self.interact(name, args)
        if name == "find_app":
            q = key(args["query"])

            def score(pair):
                return max(
                    (
                        1 if q in n else SequenceMatcher(None, q, n).ratio()
                        for n in pair[1]
                    ),
                    default=0,
                )

            matches = sorted(catalog().values(), key=score, reverse=True)
            return {
                "matches": [
                    a.get_name() for a, n in matches[:5] if score((a, n)) > 0.36
                ]
            }
        if name == "audio_state":
            vol = run("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@").decode().strip()
            try:
                status = run("playerctl", "status").decode().strip()
            except sp.CalledProcessError:
                status = "no active player"
            return {"volume": vol, "playback": status}
        if name not in ("qutebrowser", "follow_hint"):
            self.hint_frame = self.fallback = None
        self.frame = None
        v = ""
        if name == "open_app":
            a, v = "open", args["name"]
        elif name == "website":
            a, v = "website", args["domain"]
        elif name == "search":
            a = {
                "spotify": "spotify_search",
                "qutebrowser": "qute_search",
                "firefox": "search_web",
            }[args["app"]]
            v = args["query"]
        elif name == "qutebrowser":
            a, v = "qute", args["action"]
        elif name == "follow_hint":
            a, v = "qute_hint", args["label"].lower()
        elif name == "media" and args["player"] == "spotify":
            a, v = "spotify_media", args["action"]
        elif name in ("media", "audio"):
            a = args["action"]
        elif name == "volume":
            a, v = "volume", str(args["percent"])
        elif name == "workspace":
            a, v = "workspace", str(args["number"])
        elif name == "terminal":
            a, v = "terminal", args["view"]
        elif name == "resume_opencode":
            a = "opencode_continue"
        else:
            raise ValueError
        a, v = actions.validate(a, v)
        if a in ("qute", "qute_hint"):
            if a == "qute" and not is_qute(active()):
                foreground("qutebrowser")
            return self.browser(a, v)
        if a == "open" and v != "opencode" and "kitty" in catalog()[v][1]:
            a, v = "terminal", "shell"
        if a in ("terminal", "opencode_continue") or (a == "open" and v == "opencode"):
            return tiled_launch("kitty", lambda: actions.execute(a, v))
        if a in ("website", "qute_search", "search_web"):
            return tiled_launch(
                "firefox" if a == "search_web" else "qutebrowser",
                lambda: actions.execute(a, v),
            )
        actions.execute(a, v)
        if name in ("audio", "volume", "media"):
            return self.invoke("audio_state", {})
        if a == "open" and v != "opencode":
            for _ in range(12):
                check()
                if window(v):
                    break
                time.sleep(0.2)
        time.sleep(0.35)
        return {"dispatched": name, **state()}
