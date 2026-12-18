"""Trace assignments in selected open buffers. Run only on small smoke tests."""
import dis
import json
import runpy
import sys
from functools import lru_cache
from pathlib import Path


def describe(value, depth=0):
    package = type(value).__module__.split(".")[0]
    if package in {"numpy", "torch", "pandas", "polars", "jaxlib", "jax"}:
        shape = getattr(value, "shape", None)
        if shape is not None:
            dtype = str(getattr(value, "dtype", type(value).__name__)).removeprefix("torch.")
            device = getattr(value, "device", "") if package == "torch" else ""
            return f"{list(shape)} {dtype} {device}".strip()
    if package == "PIL" and hasattr(value, "mode"):
        return f"PIL {value.mode} {value.size}"
    if depth < 2 and type(value) in (list, tuple, dict):
        items = value.values() if isinstance(value, dict) else value
        from itertools import islice
        parts = [describe(item, depth + 1) for item in islice(items, 3)]
        return " / ".join(filter(None, parts))


@lru_cache(None)
def stores(code):
    names = {}
    for op in dis.get_instructions(code):
        if op.opname in {"STORE_FAST", "STORE_NAME", "STORE_DEREF", "STORE_GLOBAL"}:
            names.setdefault(op.positions.lineno, set()).add(op.argval)
        elif op.opname == "STORE_FAST_STORE_FAST" and isinstance(op.argval, tuple):
            names.setdefault(op.positions.lineno, set()).update(op.argval)
    return names


def main():
    _, output, script, *files = sys.argv
    targets = set(files)
    results = {}

    def trace(frame, event, arg):
        code = frame.f_code
        if code.co_filename not in targets:
            return
        assignments = stores(code)
        pending = None

        def step(frame, event, arg):
            nonlocal pending
            if pending and event != "exception":
                for name in assignments.get(pending, ()):
                    try:
                        info = describe(frame.f_locals.get(name, frame.f_globals.get(name)))
                    except Exception:
                        continue
                    results.setdefault(code.co_filename, {}).setdefault(pending, {})[name] = info
            pending = frame.f_lineno if event == "line" else None
            return step

        return step

    sys.argv = [script]
    sys.path[:1] = [str(Path(script).parent), str(Path.cwd())]
    sys.settrace(trace)
    try:
        runpy.run_path(script, run_name="__main__")
    finally:
        sys.settrace(None)
        Path(output).write_text(json.dumps(results))


if __name__ == "__main__":
    main()
