"""Paired F2 benchmark. No microphone, keyboard or cloud inference."""

import argparse
import json
import os
import re
import subprocess as sp
import time
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

from dictate import dictation as d

URL = "https://datasets-server.huggingface.co/first-rows?dataset=google%2Ffleurs&config=nl_nl&split=test"
PROMPTS = {
    "none": "",
    "old": "Nederlands en Engels. OpenCode, Hyprland, GitHub, API, TypeScript.",
    "terms": "Pareto frontier, OpenCode, Hyprland, Qutebrowser.",
}
TECH = [
    ("Ik wil dat je de Pareto frontier vindt van fruit en groente.", "Pareto frontier"),
    (
        "De smaak en de voedingswaarde bepalen samen de Pareto frontier.",
        "Pareto frontier",
    ),
    ("Open Qutebrowser en zoek naar de documentatie van Hyprland.", "Hyprland"),
    ("Ik wil dat je dit in OpenCode implementeert.", "OpenCode"),
]


def words(text):
    return re.findall(r"\w+", text.casefold())


def errors(ref, hyp):
    prev = list(range(len(hyp) + 1))
    for i, a in enumerate(ref, 1):
        row = [i]
        for j, b in enumerate(hyp, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j - 1] + (a != b)))
        prev = row
    return prev[-1]


def convert(data, raw=False):
    fmt = ["-f", "s16le", "-ar", "22050", "-ac", "1"] if raw else []
    return sp.check_output(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            *fmt,
            "-i",
            "-",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "-",
        ],
        input=data,
    )


def piper(text):
    raw = sp.check_output(
        [d.ROOT / "tts/bin/piper", "-m", d.ROOT / "pim.onnx", "--output-raw"],
        input=text.encode(),
    )
    return convert(raw, True)


def cases(args):
    if args.personal:
        for path in sorted(args.personal.glob("*.wav")):
            yield (
                "personal",
                path.stem,
                path.with_suffix(".txt").read_text().strip(),
                convert(path.read_bytes()),
                "",
            )
        return
    if args.pairs:
        with urlopen(URL, timeout=30) as f:
            rows = json.load(f)["rows"]
        for entry in rows[: args.pairs]:
            row = entry["row"]
            ref = row["raw_transcription"]
            with urlopen(row["audio"][0]["src"], timeout=30) as f:
                pcm = convert(f.read())
            yield "human", entry["row_idx"], ref, pcm, ""
            yield "piper", entry["row_idx"], ref, piper(ref), ""
    for i, (ref, term) in enumerate(TECH):
        yield "tech", i, ref, piper(ref), term


def windows(pcm):
    # Deterministic F2 cadence, independent of disk buffering and GPU load.
    previous = 0
    while pcm:
        size = min(len(pcm), previous + d.STEP if previous else d.RATE, 12 * d.RATE)
        cut = d.boundary(pcm[:size], size == len(pcm), previous)
        yield pcm[: cut or size], bool(cut)
        if cut:
            pcm = pcm[cut:]
            previous = 0
        else:
            previous = size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=6)
    parser.add_argument(
        "--personal", type=Path, help="Local pairs: name.wav and name.txt"
    )
    parser.add_argument("--prompts", nargs="+", choices=PROMPTS, default=list(PROMPTS))
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    dataset = list(cases(args))
    if not dataset:
        parser.error("No recordings found")
    for variant in args.prompts:
        totals = defaultdict(lambda: [0, 0, 0, 0, 0])
        cmd = [
            d.ROOT / "whisper-live/bin/dictate-whisper",
            d.ROOT / "large-v3-turbo-q5.bin",
            d.ROOT / "gpu/lib",
        ]
        if PROMPTS[variant]:
            cmd.append(PROMPTS[variant])
        env = dict(
            os.environ,
            VK_DRIVER_FILES="/run/opengl-driver/share/vulkan/icd.d/nvidia_icd.json",
        )
        with sp.Popen(
            cmd, env=env, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL
        ) as worker:
            for group, idx, ref, pcm, term in dataset:
                start = time.monotonic()
                hyp = "".join(d.transcribe(worker, windows(pcm)))
                edits = errors(words(ref), words(hyp))
                hit = bool(term and " ".join(words(term)) in " ".join(words(hyp)))
                total = totals[group]
                for k, v in enumerate((edits, len(words(ref)), hit, bool(term), 1)):
                    total[k] += v
                if args.verbose:
                    print(
                        variant,
                        group,
                        idx,
                        edits,
                        round(time.monotonic() - start, 2),
                        ref,
                        "=>",
                        hyp,
                        flush=True,
                    )
        for group, (err, n, hits, terms, count) in totals.items():
            print(
                variant,
                group,
                count,
                f"WER={err}/{n}={err / n:.1%}" if n else f"insertions={err}",
                f"terms={hits}/{terms}" if terms else "",
                flush=True,
            )


if __name__ == "__main__":
    main()
