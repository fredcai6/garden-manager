"""Stage 2 of the video pipeline: what was said, and when.

    transcribe(audio.wav) -> [{"t": 12.0, "end": 21.4, "text": "kumquat's still yellow"}]

Talks to any OpenAI-style chat endpoint that takes `input_audio` (built for
Qwen3-ASR under llama.cpp). Set GARDEN_ASR_URL, e.g. http://localhost:8006/v1.

The model gives no timestamps, so the audio is cut into short pieces at the
quietest moment near every CHUNK_S seconds, and each piece keeps its start time.
Pieces with no sound in them are never sent: given silence, the model makes up
a sentence instead of returning nothing.
"""

from __future__ import annotations

import array
import base64
import io
import json
import math
import os
import re
import sys
import urllib.request
import wave
from pathlib import Path

RATE = 16000
CHUNK_S = 10.0
SEARCH_S = 2.5  # look this far either side of the target for a quiet place to cut
WINDOW_S = 0.1
SILENT_RMS = 60  # of 32768; about -55 dB, below any outdoor recording with a voice in it
TIMEOUT_S = 240


def asr_url() -> str:
    return os.environ.get("GARDEN_ASR_URL", "").rstrip("/")


def read_wav(path: Path) -> array.array:
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise ValueError(f"{path} is not 16 kHz mono 16-bit")
        samples = array.array("h", w.readframes(w.getnframes()))
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def loudness(samples: array.array) -> list[float]:
    """RMS of each WINDOW_S window."""
    n = int(RATE * WINDOW_S)
    out = []
    for i in range(0, len(samples), n):
        part = samples[i : i + n]
        out.append(math.sqrt(sum(s * s for s in part) / len(part)))
    return out


def cut_points(levels: list[float]) -> list[tuple[int, int]]:
    """Split into pieces of about CHUNK_S, cutting at quiet windows. Indexes are windows."""
    step, reach = round(CHUNK_S / WINDOW_S), round(SEARCH_S / WINDOW_S)
    pieces, start = [], 0
    while len(levels) - start > step + reach:
        lo = start + step - reach
        cut = min(range(lo, start + step + reach), key=lambda i: levels[i])
        pieces.append((start, cut))
        start = cut
    if start < len(levels):
        pieces.append((start, len(levels)))
    return pieces


def clean(raw: str) -> str:
    """Drop the `language English<asr_text>` wrapper Qwen3-ASR puts around its answer."""
    text = re.sub(r"^\s*(language\s*[A-Za-z \-]*)?<asr_text>", "", raw, flags=re.I)
    return re.sub(r"</asr_text>\s*$", "", text, flags=re.I).strip()


def echoes_hints(text: str, names: list[str]) -> bool:
    """With no speech to hear, the model reads the hints back: three names in a row, in order."""
    flat = re.sub(r"\W+", " ", text.lower())
    lowered = [re.sub(r"\W+", " ", n.lower()).strip() for n in names]
    return any(" ".join(lowered[i : i + 3]) in flat for i in range(len(lowered) - 2))


def ask(url: str, samples: array.array, names: list[str]) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())
    messages: list[dict] = []
    if names:  # a system message only: in the user message the model reads the list back
        messages.append({"role": "system", "content": ", ".join(names)})
    messages.append({"role": "user", "content": [
        {"type": "text", "text": "Transcribe audio to text"},
        {"type": "input_audio", "input_audio": {"data": base64.b64encode(buf.getvalue()).decode(), "format": "wav"}},
    ]})
    body = json.dumps({"model": os.environ.get("GARDEN_ASR_MODEL", "local-asr"), "temperature": 0,
                       "max_tokens": 1024, "messages": messages}).encode()
    req = urllib.request.Request(f"{url}/chat/completions", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return clean(json.load(r)["choices"][0]["message"]["content"] or "")


def transcribe(wav: Path, url: str, names: list[str] | None = None) -> list[dict]:
    samples = read_wav(wav)
    levels = loudness(samples)
    n = int(RATE * WINDOW_S)
    out = []
    for a, b in cut_points(levels):
        if max(levels[a:b]) < SILENT_RMS:
            continue
        text = ask(url, samples[a * n : b * n], names or [])
        if text and not echoes_hints(text, names or []):
            out.append({"t": round(a * WINDOW_S, 1), "end": round(min(b * n, len(samples)) / RATE, 1), "text": text})
    return out
