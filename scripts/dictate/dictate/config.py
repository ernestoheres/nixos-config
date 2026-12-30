import os
from pathlib import Path

ROOT = Path(os.environ.get("DICTATE_DATA", Path.home() / ".local/share/dictate"))
ENV = Path(os.environ.get("DICTATE_ENV", Path.home() / ".config/dictate/.env"))
STOP = Path(os.environ["XDG_RUNTIME_DIR"]) / "command" / "cancel"
PROJECT = Path(__file__).resolve().parents[3]


def load():
    config = {}
    for line in ENV.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() and not key.lstrip().startswith("#"):
            config[key.strip()] = value.strip().strip("\"'")
    return config
