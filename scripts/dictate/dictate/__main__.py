import sys
from urllib import error

from .agent import agent
from .config import load
from .context import start_task
from .desktop import Desktop
from .runtime import Cancelled, log
from . import runner
from .speech import inform


def main():
    cfg = load()
    text = sys.stdin.read().strip()
    if not text:
        return
    try:
        if runner.requested(text):
            return inform(runner.play())
        task, instruction = start_task(text)
        if task is None:
            return inform(instruction)
        answer = agent(instruction, cfg, Desktop(), task)
        inform(answer)
        costs = cfg.get("_costs", [])
        log(
            f"agent ended requests={len(costs)} usd={sum(costs) if None not in costs else 'unknown'}"
        )
    except Cancelled:
        inform("Gestopt.")
    except error.HTTPError as e:
        log(f"OpenRouter HTTP {e.code}")
        inform(f"OpenRouter HTTP {e.code}")
    except Exception as e:
        log("agent failed " + type(e).__name__)
        inform("Agentfout: " + type(e).__name__)


if __name__ == "__main__":
    main()
