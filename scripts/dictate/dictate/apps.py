from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from gi.repository import Gio


def key(name):
    return "".join(c for c in name.casefold() if c.isalnum())


@lru_cache(maxsize=1)
def catalog():
    entries = {}
    for app in Gio.AppInfo.get_all():
        if not app.should_show() or not app.get_id():
            continue
        stem = app.get_id().removesuffix(".desktop")
        names = [
            app.get_name(),
            stem,
            stem.split(".")[-1],
            app.get_startup_wm_class(),
            Path(app.get_executable() or "").name,
        ]
        aliases = {key(n) for n in names if n} - {
            "",
            "env",
            "flatpak",
            "java",
            "electron",
            "python3",
            "sh",
            "bash",
            "wine",
        }
        entries[app.get_id()] = (app, aliases)
    return entries


def resolve(name):
    query = key(name)
    if not query:
        raise ValueError
    if query == "opencode":
        return "opencode"
    exact = [i for i in catalog() if key(i.removesuffix(".desktop")) == query]
    if len(exact) == 1:
        return exact[0]
    scores = sorted(
        (
            (
                max(
                    (SequenceMatcher(None, query, n).ratio() for n in names), default=0
                ),
                app_id,
            )
            for app_id, (_, names) in catalog().items()
        ),
        reverse=True,
    )
    if not scores or scores[0][0] < (1 if len(query) < 5 else 0.86):
        raise ValueError
    if len(scores) > 1 and scores[0][0] - scores[1][0] < 0.07:
        raise ValueError
    return scores[0][1]
