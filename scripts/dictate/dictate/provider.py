import json
import time
from urllib import request

from .runtime import log
from .tools import TOOLS


def complete(cfg, messages):
    body = {
        "model": cfg.get("OPENROUTER_AGENT_MODEL") or cfg["OPENROUTER_MODEL"],
        "messages": messages,
        "tools": TOOLS,
        "tool_choice": "auto",
        "parallel_tool_calls": False,
        "provider": {"sort": "latency"},
        "max_tokens": 1200,
        "reasoning": {"effort": "low"},
    }
    if body["model"] == "qwen/qwen4-35b-a3b":
        body["reasoning"] = {"enabled": False}
    req = request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        json.dumps(body).encode(),
        {
            "Authorization": "Bearer " + cfg["OPENROUTER_API_KEY"],
            "Content-Type": "application/json",
        },
    )
    started = time.monotonic()
    with request.urlopen(req, timeout=24) as response:
        data = json.load(response)
    cost = data.get("usage", {}).get("cost")
    cfg.setdefault("_costs", []).append(cost)
    log(
        f"api model={body['model']} seconds={time.monotonic() - started:.2f} usd={cost}"
    )
    return data["choices"][0]["message"]
