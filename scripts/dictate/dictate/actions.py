import re
import subprocess as sp
from pathlib import Path
from urllib import parse

from .apps import catalog, key, resolve
from .browser import QUTE
from .config import PROJECT
from .hyprland import dispatch, foreground, window

DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
TERMINAL = {
    "gpu": ["--hold", "nvidia-smi"],
    "monitor": ["btop"],
    "shell": [],
    "status": ["--hold", "git", "status", "--short", "--branch"],
}
MEDIA = ["play", "pause", "play-pause", "next", "previous"]
ACTIONS = [
    "open",
    "workspace",
    "volume",
    "louder",
    "quieter",
    "mute",
    "unmute",
    "search_web",
    "qute",
    "qute_search",
    "qute_hint",
    "spotify_search",
    "spotify_media",
    "terminal",
    "opencode_continue",
    "website",
    *MEDIA,
]


def local(text):
    t = " ".join(text.lower().split()).strip(" .,!?:")
    t = re.sub(r"\b(?:cute|qt|qute|kjoet|queue)\s*browser\b", "qutebrowser", t)
    t = t.replace("open code", "opencode")
    site = re.fullmatch(r"(?:ga naar|go to|open|bezoek|visit) (?:https://)?(.+)", t)
    if site:
        host = re.sub(r"\s*\.\s*| (?:punt|dot) ", ".", site[1])
        if DOMAIN.fullmatch(host):
            return "website", host
    for action, value, phrases in [
        (
            "terminal",
            "gpu",
            "toon gpu|toon mijn gpu|toon de gpu|show gpu|open nvidia-smi",
        ),
        ("terminal", "monitor", "open btop|open b top|open systeemmonitor"),
        (
            "terminal",
            "shell",
            "open terminal|open de terminal|open een terminal|open a terminal",
        ),
        ("terminal", "status", "toon git status|git status|show git status"),
    ]:
        if t in phrases.split("|"):
            return action, value
    m = re.fullmatch(r"(?:open|start|launch) (?:de |een |a )?(.+)", t)
    if m and not re.search(r"\b(en|and|then|daarna)\b", m[1]):
        try:
            app_id = resolve(m[1])
            if app_id == "opencode" or key(m[1]) in catalog()[app_id][1]:
                return "open", m[1]
        except ValueError:
            pass


def validate(a, v):
    if a not in ACTIONS or not isinstance(v, str):
        raise ValueError
    if a == "open":
        v = resolve(v)
    elif a == "website":
        v = v.lower().removeprefix("https://").removesuffix("/")
        if len(v) > 253 or not DOMAIN.fullmatch(v):
            raise ValueError
    elif a in ("volume", "workspace"):
        if not re.fullmatch("[0-9]{1,3}", v):
            raise ValueError
        v = int(v)
        if not (0 <= v <= 100 if a == "volume" else 1 <= v <= 10):
            raise ValueError
    elif a in ("qute", "terminal", "spotify_media"):
        if v not in {"qute": QUTE, "terminal": TERMINAL, "spotify_media": MEDIA}[a]:
            raise ValueError
    elif a == "qute_hint":
        if not re.fullmatch("[a-z]{1,6}", v):
            raise ValueError
    elif a in ("search_web", "spotify_search", "qute_search"):
        if not v.strip() or len(v) > 400:
            raise ValueError
    elif v:
        raise ValueError
    return a, v


def launch(*args):
    sp.Popen(
        args,
        cwd=Path.home(),
        stdin=sp.DEVNULL,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        start_new_session=True,
    )


def execute(a, v):
    if a == "opencode_continue" or (a == "open" and v == "opencode"):
        launch(
            "kitty",
            "--directory",
            str(PROJECT),
            "opencode",
            *(["--continue"] if a == "opencode_continue" else []),
        )
    elif a == "terminal":
        launch("kitty", "--directory", str(PROJECT), *TERMINAL[v])
    elif a == "website":
        launch("qutebrowser", "--target", "window", "https://" + v)
    elif a == "qute_search":
        launch(
            "qutebrowser",
            "--target",
            "window",
            "https://www.google.com/search?" + parse.urlencode({"q": v}),
        )
    elif a == "spotify_search":
        if window("spotify"):
            foreground("spotify")
        launch("spotify", "spotify:search:" + parse.quote(v, safe=""))
    elif a == "spotify_media":
        foreground("spotify")
        sp.run(["playerctl", "--player=spotify", v], check=True)
    elif a == "open":
        target = window(v)
        if target:
            dispatch(f'focus({{window="{target}"}})')
        else:
            launch("gio", "launch", catalog()[v][0].get_filename())
    elif a == "workspace":
        dispatch(f"focus({{workspace={v}}})")
    elif a == "search_web":
        launch(
            "firefox",
            "--new-window",
            "https://www.google.com/search?" + parse.urlencode({"q": v}),
        )
    elif a in MEDIA:
        sp.run(["playerctl", a], check=True)
    elif a in ("mute", "unmute"):
        sp.run(
            ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if a == "mute" else "0"],
            check=True,
        )
    elif a in ("volume", "louder", "quieter"):
        level = {"louder": "5%+", "quieter": "5%-"}.get(a, f"{v}%")
        sp.run(
            ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", level],
            check=True,
        )
