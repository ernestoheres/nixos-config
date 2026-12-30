import re
import subprocess
import sys
import wave
from pathlib import Path


def split(source):
    log = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-i",
            str(source),
            "-af",
            "silencedetect=noise=-38dB:d=0.45",
            "-f",
            "null",
            "-",
        ],
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    ).stderr

    with wave.open(str(source)) as audio:
        rate = audio.getframerate()
        duration = audio.getnframes() / rate
        cuts = [0]
        for start, end in re.findall(
            r"silence_start: ([\d.]+).*?silence_end: ([\d.]+)", log, re.S
        ):
            # Keep short phrases with their neighbours for language detection.
            if float(start) - cuts[-1] >= 1.2 and duration - float(end) >= 1.2:
                cuts.append((float(start) + float(end)) / 2)
        if len(cuts) > 1:
            for i, end in enumerate(cuts[1:] + [duration]):
                with wave.open(str(source.with_name(f"part-{i:04}.wav")), "wb") as part:
                    part.setparams(audio.getparams())
                    part.writeframes(audio.readframes(round(end * rate) - audio.tell()))


if __name__ == "__main__":
    split(Path(sys.argv[1]))
