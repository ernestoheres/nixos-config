import re
import subprocess as sp

from .config import ROOT, STOP
from .runtime import log


def inform(msg):
    # Never write agent text, screenshots or transcripts to the journal.
    sp.run(
        [
            "hyprctl",
            "notify",
            "-1",
            "5000",
            "rgb(55ddaa)",
            "F3: " + " ".join(msg.split())[:220],
        ],
        stdout=sp.DEVNULL,
    )
    if STOP.exists():
        return
    speech = " ".join(re.sub(r"[*`_#]", "", msg).split())[:300]
    if not speech:
        return
    try:
        audio = sp.check_output(
            [ROOT / "tts/bin/piper", "-m", ROOT / "pim.onnx", "--output-raw"],
            input=(speech + "\n").encode(),
            stderr=sp.DEVNULL,
            timeout=20,
        )
        if not audio or STOP.exists():
            return
        sp.run(
            [
                "pw-play",
                "--raw",
                "--rate",
                "22050",
                "--channels",
                "1",
                "--format",
                "s16",
                "-",
            ],
            input=audio,
            check=True,
            timeout=55,
        )
    except (OSError, sp.SubprocessError) as exc:
        log("speech failed: " + type(exc).__name__)
