import getpass
import hashlib
import json
import os
import socket
from pathlib import Path

from .config import ROOT
from .runtime import run

QUTE = {
    "hints": "hint --mode letter all",
    "link_hints": "hint --mode letter links",
    "input_hints": "hint --mode letter inputs",
    "new_tab_hints": "hint --mode letter links tab-fg",
    "top": "scroll-to-perc 0",
    "bottom": "scroll-to-perc 100",
    "down": "scroll-page 0 0.8",
    "up": "scroll-page 0 -0.8",
    "next": "tab-next",
    "previous": "tab-prev",
    "back": "back",
    "forward": "forward",
    "reload": "reload",
}


def is_qute(w):
    return w.get("class", "").lower().split(".")[-1] == "qutebrowser"


def qute_command(cmd):
    # Qutebrowser 3.7 misc/ipc.py, default profile. Only retry before any data is sent.
    suffix = hashlib.md5(getpass.getuser().encode(), usedforsecurity=False).hexdigest()
    path = Path(os.environ["XDG_RUNTIME_DIR"]) / "qutebrowser" / ("ipc-" + suffix)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(0.4)
        try:
            sock.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):
            run("qutebrowser", ":" + cmd)
            return
        data = {
            "protocol_version": 1,
            "args": [":" + cmd],
            "target_arg": "auto",
            "cwd": str(ROOT),
        }
        sock.sendall((json.dumps(data) + "\n").encode())
