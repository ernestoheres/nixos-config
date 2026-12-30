"""Local F2 dictation. Append confirmed words; never backspace into user input."""

import json
import os
import struct
import subprocess as sp
import sys
import time
from array import array
from difflib import SequenceMatcher
from pathlib import Path

from .config import ROOT

RATE = 32000  # bytes/s: 16 kHz, mono, s16le
FRAME = RATE // 50
STEP = int(0.75 * RATE)


def normalized(words):
    return [word.casefold().strip(".,!?;:") for word in words]


def remove_loops(words):
    # Collapse repeated phrases, but keep natural doubles such as 'heel heel'.
    kept = []
    for word in words:
        kept.append(word)
        for size in range(1, min(12, len(kept) // 2) + 1):
            if size == 1 and (len(kept) < 3 or len(set(normalized(kept[-3:]))) != 1):
                continue
            if normalized(kept[-size:]) == normalized(kept[-2 * size : -size]):
                del kept[-size:]
                break
    return kept


class StableText:
    def __init__(self):
        self.previous = []
        self.written = []

    def update(self, text, final):
        words = remove_loops(text.split())
        current = normalized(words)
        limit = len(words)
        if not final:
            limit = 0
            for old, new in zip(self.previous, current[:-1]):
                if old != new:
                    break
                limit += 1
        self.previous = current
        # A later decode can merge or split earlier words. Align the last
        # confirmed words before deciding which suffix is actually new.
        start = len(self.written)
        if self.written and current[:start] != self.written:
            matches = SequenceMatcher(None, self.written, current, autojunk=False)
            for block in matches.get_matching_blocks():
                if block.size and block.a + block.size == len(self.written):
                    start = block.b + block.size
                    break
        if limit <= start:
            return ""
        self.written = current[:limit]
        return " ".join(words[start:limit])


def boundary(audio, closed, last=0):
    """Return a completed phrase length, or zero to keep accumulating audio."""
    if closed and len(audio) <= RATE * 12:
        return len(audio)
    if len(audio) < RATE:
        return 0
    quiet = 0
    best = (float("inf"), len(audio))
    for pos in range(0, min(len(audio), RATE * 12) - FRAME + 1, FRAME):
        samples = array("h", audio[pos : pos + FRAME])
        peak = max(max(samples), -min(samples))
        quiet = quiet + FRAME if peak < 450 else 0
        if pos >= max(RATE, last) and quiet >= 0.38 * RATE:
            return pos + FRAME
        if pos >= max(9 * RATE, last):
            best = min(best, (peak, pos + FRAME // 2))
    return best[1] if len(audio) >= 12 * RATE else 0


def decode(worker, pcm):
    samples = array("h", pcm)
    if len(samples) < 4000 or max(max(samples), -min(samples)) < 450:
        return ""
    worker.stdin.write(struct.pack("<I", len(samples)) + pcm)
    worker.stdin.flush()
    line = worker.stdout.readline()
    if not line:
        raise BrokenPipeError("Whisper stopped")
    return line.decode("utf-8", errors="replace").strip()


def audio_windows(folder):
    """Tail the recording while Bash handles release, mic locking and cleanup."""
    path = folder / "voice.wav"
    closed = folder / "closed"
    header = b""
    while True:
        if path.exists():
            with path.open("rb") as f:
                header = f.read(4096)
        pos = 12
        while pos + 8 <= len(header) and header[pos : pos + 4] != b"data":
            size = struct.unpack_from("<I", header, pos + 4)[0]
            pos += 8 + size + size % 2
        if pos + 8 <= len(header):
            break
        if closed.exists():
            raise ValueError("Missing WAV data")
        time.sleep(0.035)
    offset = pos + 8
    last = 0
    with path.open("rb", buffering=0) as f:
        while True:
            final = closed.exists()
            available = (path.stat().st_size - offset) // 2 * 2
            if final and available <= 0:
                break
            if not final and available < (last + STEP if last else RATE):
                time.sleep(0.035)
                continue
            f.seek(offset)
            pcm = f.read(min(available, 12 * RATE))
            # Never rewind into audio already transcribed in a partial window.
            cut = boundary(pcm, final and available <= len(pcm), last)
            if cut:
                yield pcm[:cut], True
                offset += cut
                last = 0
            else:
                yield pcm, False
                last = len(pcm)


def focused():
    return json.loads(sp.check_output(["hyprctl", "activewindow", "-j"])).get("address")


def transcribe(worker, windows):
    """Produce exactly the fragments sent to wtype, including their spacing."""
    stable = StableText()
    recent = []
    for pcm, final in windows:
        extra = stable.update(decode(worker, pcm), final)
        if final:
            stable = StableText()
        if not extra:
            continue
        combined = remove_loops(recent + extra.split())
        extra = " ".join(combined[len(recent) :])
        if not extra:
            continue
        prefix = " " if recent and extra[0] not in ",.!?;:" else ""
        recent = combined[-24:]
        yield prefix + extra


def dictate(folder, target):
    env = dict(
        os.environ,
        VK_DRIVER_FILES="/run/opengl-driver/share/vulkan/icd.d/nvidia_icd.json",
    )
    args = [
        ROOT / "whisper-live/bin/dictate-whisper",
        ROOT / "large-v3-turbo-q5.bin",
        ROOT / "gpu/lib",
    ]
    typed = False
    with sp.Popen(
        args, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL, env=env
    ) as worker:
        try:
            for extra in transcribe(worker, audio_windows(folder)):
                if focused() != target:
                    return 3
                (folder / "inserted").touch()
                sp.run(
                    [ROOT / "tools-1/bin/wtype", "-"],
                    input=extra.encode(),
                    check=True,
                )
                typed = True
        finally:
            worker.stdin.close()
    return 0 if typed else 4


if __name__ == "__main__":
    sys.exit(dictate(Path(sys.argv[1]), sys.argv[2]))
