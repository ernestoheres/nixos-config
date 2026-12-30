import json

from .actions import MEDIA, TERMINAL
from .browser import QUTE
from .input_batch import BATCH_SCHEMA, KEYS, validate as validate_batch


def tool(name, description, /, **params):
    fields = {}
    for k, spec in params.items():
        if isinstance(spec, dict):
            fields[k] = spec
        elif isinstance(spec, list):
            fields[k] = {"type": "string", "enum": spec}
        elif spec is int:
            fields[k] = {"type": "integer", "minimum": 0, "maximum": 1000}
        else:
            fields[k] = {"type": "string", "description": spec}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": fields,
                "required": list(fields),
                "additionalProperties": False,
            },
        },
    }


TOOLS = [
    tool(
        "find_app",
        "Discover nearby app names from the installed app menu.",
        query="Spoken app name or keyword",
    ),
    tool(
        "open_app", "Launch or focus an installed application.", name="Application name"
    ),
    tool("foreground", "Check the active app and workspace, without a screenshot."),
    tool(
        "screenshot", "Inspect the foreground window. Call again after each UI change."
    ),
    tool(
        "click",
        "Left click on the last screenshot. Coordinates NORMALIZED 0..1000 from top left.",
        x=int,
        y=int,
    ),
    tool(
        "press",
        "Press one navigation key or shortcut after a screenshot.",
        key=KEYS,
    ),
    tool(
        "input_batch",
        "Apply up to 12 predictable inputs in order, within the last screenshot's window, then observe once. "
        "Use click/double_click with x,y, stroke with ordered points (draw or drag with left held), "
        "press with key, type_text with text. Coordinates are normalized 0–1000. Put Return last.",
        actions=BATCH_SCHEMA,
    ),
    tool(
        "type_text",
        "Type plain text into a visible field. Does not submit.",
        text="Single line draft or search query",
    ),
    tool("scroll", "Scroll one page in the active app.", direction=["up", "down"]),
    tool(
        "website",
        "Open an explicitly requested domain in Qutebrowser.",
        domain="Bare domain, e.g. nos.nl",
    ),
    tool(
        "search",
        "Search the web or Spotify.",
        app=["qutebrowser", "firefox", "spotify"],
        query="Search terms",
    ),
    tool(
        "qutebrowser",
        "Keyboard-first browser control. Returns the new screenshot, including badges for hint actions.",
        action=list(QUTE),
    ),
    tool(
        "follow_hint",
        "Activate a visible Qutebrowser badge for a link, field or button. Returns the result image.",
        label="Exact visible hint letters",
    ),
    tool("media", "Control playback.", player=["spotify", "current"], action=MEDIA),
    tool("audio_state", "Observe volume and current playback status."),
    tool("volume", "Set output volume in percent.", percent=int),
    tool("audio", "Adjust sound.", action=["mute", "unmute", "louder", "quieter"]),
    tool("workspace", "Focus a numbered workspace.", number=int),
    tool(
        "terminal",
        "Open a terminal, GPU monitor, system monitor or git status.",
        view=list(TERMINAL),
    ),
    tool("resume_opencode", "Resume the latest OpenCode session."),
]
SCHEMAS = {
    t["function"]["name"]: t["function"]["parameters"]["properties"] for t in TOOLS
}


def invoke(device, call):
    name = call["name"]
    fields = SCHEMAS[name]
    args = json.loads(call["arguments"] or "{}")
    if not isinstance(args, dict) or args.keys() != fields.keys():
        raise ValueError
    for k, val in args.items():
        spec = fields[k]
        if spec["type"] == "array":
            validate_batch(val)
        elif spec["type"] == "integer":
            if type(val) is not int or not 0 <= val <= 1000:
                raise ValueError
        elif (
            not isinstance(val, str)
            or not val.strip()
            or len(val) > 400
            or ("enum" in spec and val not in spec["enum"])
        ):
            raise ValueError
    return device.invoke(name, args)
