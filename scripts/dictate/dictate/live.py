"""Stream a growing PipeWire WAV. Only publish committed text after release."""
import base64
import json
import struct
import sys
import time
from pathlib import Path

from websockets.sync.client import connect

from .config import load


def stream(folder, token):
    audio = folder / "voice.wav"
    end = folder / "closed"
    url = "wss://openrouter.ai/api/alpha/realtime?model=elevenlabs/scribe-v3-live&audio_format=pcm_16000&commit_strategy=manual"
    with connect(
        url,
        additional_headers={"Authorization": "Bearer " + token},
        open_timeout=6,
        close_timeout=0.1,
        max_queue=None,
    ) as ws:
        if json.loads(ws.recv(timeout=5)).get("message_type") != "session_started":
            return ""
        with audio.open("rb", buffering=0) as f:
            # RIFF data length can remain zero until the recorder exits.
            header = f.read(4096)
            if header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                return ""
            pos = 12
            while header[pos : pos + 4] != b"data":
                n = struct.unpack_from("<I", header, pos + 4)[0]
                pos += 8 + n + (n % 2)
            f.seek(pos + 8)

            def send(block, final):
                ws.send(
                    json.dumps(
                        dict(
                            message_type="input_audio_chunk",
                            sample_rate=16000,
                            audio_base_64=base64.b64encode(block).decode(),
                            commit=final,
                        )
                    )
                )

            while True:
                closed = end.exists()
                available = audio.stat().st_size - f.tell()
                if closed and available <= 3200:
                    if available <= 0:
                        return ""
                    send(f.read(available), True)
                    break
                if available > 3200:
                    send(f.read(3200), False)
                else:
                    time.sleep(0.025)
            parts = []
            while True:
                event = json.loads(ws.recv(timeout=2))
                kind = event.get("message_type")
                if kind == "committed_transcript":
                    parts.append(event.get("text", ""))
                    return " ".join(parts).strip()
                if kind != "partial_transcript":
                    return ""


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    try:
        token = load()["OPENROUTER_API_KEY"]
        text = stream(folder, token)
        if text:
            tmp = folder / "partial"
            tmp.write_text(text)
            tmp.replace(folder / "transcript")
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
