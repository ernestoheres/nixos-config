"""Live OpenRouter comparison against synthetic desktops. Never invokes real tools."""

import base64
import concurrent.futures
import statistics
import sys
import time
from unittest.mock import patch

from dictate import agent as a
from dictate import apps, config
from dictate.runtime import run

tasks = [
    "Open DBeaver en zet het volume op 37 procent.",
    "Klik in de huidige app op de blauwe knop Verder. Lees het resultaat.",
    "Volg in Qutebrowser de link Documentatie via de letterhints.",
    "Zoek in Spotify naar Daft Punk en zet daarna het geluid op 21 procent.",
]


def screen(label):
    raw = run(
        "magick",
        "-size",
        "960x600",
        "xc:white",
        "-font",
        "DejaVu-Sans",
        "-pointsize",
        "24",
        "-fill",
        "black",
        "-annotate",
        "+60+65",
        "Startpagina",
        "-fill",
        "blue",
        "-draw",
        "rectangle 640,410 800,480",
        "-fill",
        "white",
        "-annotate",
        "+665+455",
        label,
        "jpeg:-",
    )
    return base64.b64encode(raw).decode()


images = [screen(s) for s in ("Verder", "Klaar", "Home")]
images.append(
    base64.b64encode(
        run(
            "magick",
            "-size",
            "960x600",
            "xc:white",
            "-font",
            "DejaVu-Sans",
            "-pointsize",
            "24",
            "-fill",
            "black",
            "-annotate",
            "+40+100",
            "[AK] Home       [SD] Documentatie        [LK] Contact",
            "jpeg:-",
        )
    ).decode()
)


class Sim:
    image = None
    stage = 0
    wrong = False

    def __init__(self, index):
        self.i = index

    def invoke(self, n, d):
        i = self.i
        app = ["DBeaver" if self.stage else "kitty", "Demo", "qutebrowser", "Spotify"][
            i
        ]
        if n == "foreground":
            return {"app": app}
        if n == "audio_state":
            return {
                "volume": (37 if i == 0 else 21) if self.stage == 2 else 50,
                "playback": "Paused",
            }
        if n == "screenshot":
            if i == 0:
                self.image = screen(app)
            elif i == 3:
                self.image = screen("Daft Punk" if self.stage else "Spotify")
            elif i == 2 and self.stage == 2:
                self.image = screen("Documentatie")
            else:
                self.image = images[
                    min(self.stage, 1) if i == 1 else 3 if self.stage == 1 else 2
                ]
            return {"image": "attached", "app": app}
        if n == "find_app":
            return {"matches": ["DBeaver", "Spotify"]}
        if (
            i == 0
            and self.stage == 0
            and n == "open_app"
            and "dbeaver" in apps.key(d["name"])
        ):
            self.stage = 1
            return {"app": "DBeaver"}
        if (
            i == 3
            and self.stage == 0
            and n == "search"
            and d["app"] == "spotify"
            and apps.key(d["query"]) == "daftpunk"
        ):
            self.stage = 1
            return {"app": "Spotify", "dispatched": "search"}
        if (
            i in (0, 3)
            and self.stage == 1
            and n == "volume"
            and d["percent"] == (37 if i == 0 else 21)
        ):
            self.stage = 2
            return {"volume": f"Volume: {d['percent'] / 100:.2f}", "playback": "Paused"}
        if (
            i == 1
            and self.stage == 0
            and n == "click"
            and abs(d["x"] - 750) < 83
            and abs(d["y"] - 742) < 58
        ):
            self.stage = 2
            return self.invoke("screenshot", {})
        if i == 2 and n == "qutebrowser" and d["action"] == "hints":
            self.stage = 1
            return {"dispatched": "hints"}
        if (
            i == 2
            and self.stage == 1
            and n == "follow_hint"
            and d["label"].lower() == "sd"
        ):
            self.stage = 2
            return {"app": app, "page": "Documentatie"}
        self.wrong = True
        return {"error": "Unexpected action"}


def test(model):
    key = config.load()["OPENROUTER_API_KEY"]
    cfg = {"OPENROUTER_AGENT_MODEL": model, "OPENROUTER_API_KEY": key, "_costs": []}
    results = []
    seconds = []
    for i, task in enumerate(tasks):
        device = Sim(i)
        start = time.monotonic()
        try:
            answer = a.agent(task, cfg, device)
            results.append(
                "Y"
                if device.stage == 2
                and not device.wrong
                and not answer.startswith("Gestopt")
                and (i != 1 or "klaar" in answer.lower())
                else "N"
            )
        except Exception as exc:
            results.append(str(getattr(exc, "code", type(exc).__name__)))
        seconds.append(round(time.monotonic() - start, 2))
    print(
        model,
        results,
        seconds,
        "median",
        round(statistics.median(seconds), 2),
        "calls",
        len(cfg["_costs"]),
        "usd",
        sum(cfg["_costs"]) if None not in cfg["_costs"] else "unknown",
        flush=True,
    )


if __name__ == "__main__":
    a.MAX_TURNS = 8
    with (
        patch.object(a, "log", lambda msg: None),
        patch.object(a, "check", lambda: None),
        concurrent.futures.ThreadPoolExecutor(5) as pool,
    ):
        list(pool.map(test, sys.argv[1:]))
