import json
import re
import subprocess as sp
import time

from .apps import catalog, key
from .runtime import check, log, run


def active():
    return json.loads(run("hyprctl", "activewindow", "-j"))


def signature(w):
    return (
        w.get("address"),
        w.get("at"),
        w.get("size"),
        w.get("class"),
        w.get("workspace", {}).get("id"),
    )


def state():
    w = active()
    return {"app": w.get("class"), "workspace": w.get("workspace", {}).get("id")}


def dispatch(expr):
    result = sp.check_output(
        ["hyprctl", "dispatch", "hl.dsp." + expr], text=True
    ).strip()
    if result.lower() not in ("ok", ""):
        log("Hyprland: " + result[:120])
        raise RuntimeError


def window(app):
    clients = json.loads(sp.check_output(["hyprctl", "clients", "-j"]))
    for c in sorted(clients, key=lambda c: c.get("focusHistoryID", 999)):
        aliases = catalog()[app][1] if app in catalog() else {key(app)}
        if key(c["class"].split(".")[-1]) in aliases and re.fullmatch(
            "0x[0-9a-f]+", c["address"]
        ):
            return "address:" + c["address"]


def foreground(app):
    for _ in range(25):
        target = window(app)
        if target:
            break
        time.sleep(0.12)
    if not target:
        raise RuntimeError
    if (
        json.loads(sp.check_output(["hyprctl", "activewindow", "-j"])).get("address")
        == target[8:]
    ):
        return
    dispatch(f'focus({{window="{target}"}})')
    for _ in range(15):
        if (
            json.loads(sp.check_output(["hyprctl", "activewindow", "-j"])).get(
                "address"
            )
            == target[8:]
        ):
            return
        time.sleep(0.04)
    raise RuntimeError


class PlacementError(Exception):
    pass


def clients():
    return {
        w["address"]: w
        for w in json.loads(run("hyprctl", "clients", "-j"))
        if w.get("mapped")
    }


def workspace():
    return json.loads(run("hyprctl", "activeworkspace", "-j"))["id"]


def tiled_launch(app, launch):
    ws = workspace()
    old = active()
    before = clients()
    if ws <= 0 or old.get("fullscreen") or old.get("grouped"):
        raise PlacementError(
            "Verlaat volledig scherm of de venstergroep en probeer opnieuw."
        )
    launch()
    target = None
    focused = False
    moved = False
    deadline = time.monotonic() + 9
    while time.monotonic() < deadline:
        check()
        time.sleep(0.12)
        windows = clients()
        for addr, w in windows.items():
            if addr in before or not re.fullmatch("0x[0-9a-f]+", addr):
                continue
            if key(w["class"].split(".")[-1]) == app and not w.get("floating"):
                target = addr
                break
        if not target or target not in windows:
            continue
        w = windows[target]
        if w["workspace"]["id"] != ws:
            if not moved:
                dispatch(
                    f'window.move({{window="address:{target}",workspace={ws},follow=false}})'
                )
                moved = True
            continue
        if workspace() != ws:
            break
        if active().get("address") != target:
            if not focused:
                dispatch(f'focus({{window="address:{target}"}})')
                focused = True
            continue
        if w.get("hidden") or w.get("fullscreen") or w.get("grouped"):
            continue
        if old.get("address"):
            prev = windows.get(old["address"])
            if not prev or prev.get("hidden") or prev["workspace"]["id"] != ws:
                continue
            if not prev.get("floating") and all(
                min(w["at"][i] + w["size"][i], prev["at"][i] + prev["size"][i])
                > max(w["at"][i], prev["at"][i])
                for i in (0, 1)
            ):
                continue
        log(f"tiled {app} workspace={ws} verified")
        return {"verified": True, "app": app, "workspace": ws, "tiled": True}
    raise PlacementError(
        "Nieuw venster niet op de juiste plek gevonden. F3 is gestopt."
    )
