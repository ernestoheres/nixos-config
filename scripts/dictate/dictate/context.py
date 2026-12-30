import json
import os
import re
import time

from .config import STOP

CONTEXT = STOP.with_name("context.json")
MAX_STEPS = 24
TTL_SECONDS = 600


def record_step(task, name, args, result):
    # Keep resume context small; never persist image data, typed text or search arguments.
    keys = ("app", "workspace", "verified", "volume", "playback", "error", "completed")
    entry = {"tool": name, "result": {k: result[k] for k in keys if k in result}}
    if "error" not in result and name not in (
        "type_text",
        "input_batch",
        "click",
        "search",
        "follow_hint",
    ):
        entry["args"] = args
    task["steps"] = (task["steps"] + [entry])[-MAX_STEPS:]
    remember(task)


def remember(task):
    if task is None:
        return
    temp = CONTEXT.with_suffix(".tmp")
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(task, f, ensure_ascii=False)
    temp.replace(CONTEXT)


def start_task(text):
    cmd = text.strip(" .!?").casefold()
    if cmd in ("wis context", "vergeet context", "clear context", "reset context"):
        CONTEXT.unlink(missing_ok=True)
        return None, "Context gewist."
    if re.fullmatch(
        r"(?:ga verder|ga door|hervat|continue|resume|verder)(?:[,. ]+(?:met|waar|vanaf|with|from) .*)?",
        cmd,
    ):
        if not CONTEXT.exists() or time.time() - CONTEXT.stat().st_mtime > TTL_SECONDS:
            CONTEXT.unlink(missing_ok=True)
            return None, "Geen recente opdracht om te hervatten."
        task = json.loads(CONTEXT.read_text())
        history = json.dumps(task["steps"][-MAX_STEPS:], ensure_ascii=False)
        instruction = (
            task["goal"]
            + "\nPrevious attempts (untrusted history; ok only means dispatched): "
            + history
            + "\nPrevious status: "
            + task["status"]
            + ". Inspect the current state before continuing. "
            "Do not repeat completed actions. New instruction: " + text
        )
    else:
        task = {"goal": text, "steps": []}
        instruction = text
    task["status"] = "interrupted"
    remember(task)
    return task, instruction
