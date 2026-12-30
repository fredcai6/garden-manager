"""Stage 1 of the video pipeline: turn a walk-around video into a handful of good frames.

    extract_frames(video, out_dir) ->
      out_dir/frame-0007.jpg ...   sharp, visually distinct frames (EXIF-free JPEGs)
      out_dir/frames.json          [{file, t, sharpness}], plus duration and audio path
      out_dir/audio.wav            16 kHz mono narration, if the video has sound
      out_dir/transcript.json      what was said and when (stage 2, speech.py), if GARDEN_ASR_URL is set

A voice note works too: it has no picture, so only the audio parts come out.

How frames are chosen, in plain terms: sample one frame every `every_s`
seconds; score each for sharpness (how much edge detail it has, so motion blur
scores low); walk through in order and, when a frame looks nearly the same as
the last one kept, keep only the sharper of the two; finally keep the
`max_frames` sharpest. Deciding which plant each frame shows is the next stage's
job (see docs/video-pipeline.md).

ffmpeg comes from the imageio-ffmpeg package (`uv sync --extra bot`), or a
system ffmpeg on PATH.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

from . import speech

HASH_SIZE = 8
SAME_SCENE_BITS = 10  # of 64: frames closer than this count as the same view


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("no ffmpeg: install the bot extra (uv sync --extra bot) or put ffmpeg on PATH")
        return exe


def sharpness(im: Image.Image) -> float:
    small = im.convert("L")
    small.thumbnail((640, 640))
    return ImageStat.Stat(small.filter(ImageFilter.FIND_EDGES)).var[0]


def ahash(im: Image.Image) -> int:
    px = list(im.convert("L").resize((HASH_SIZE, HASH_SIZE)).tobytes())
    mean = sum(px) / len(px)
    return sum(1 << i for i, v in enumerate(px) if v > mean)


def _probe(ffmpeg: str, video: Path) -> tuple[float, bool, bool]:
    probe = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe.stderr)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    return dur, "Audio:" in probe.stderr, "Video:" in probe.stderr


def extract_frames(video: str | Path, out_dir: str | Path, every_s: float = 1.0, max_frames: int = 40,
                   names: list[str] | None = None) -> dict:
    video, out = Path(video), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ffmpeg = ffmpeg_exe()
    duration, has_audio, has_video = _probe(ffmpeg, video)

    raw = out / "_raw"
    raw.mkdir(exist_ok=True)
    if has_video:
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
             "-vf", f"fps=1/{every_s},scale='min(1600,iw)':-2", "-q:v", "3", str(raw / "s-%05d.jpg")],
            check=True,
        )

    kept: list[dict] = []
    last_hash = None
    for i, path in enumerate(sorted(raw.glob("s-*.jpg"))):
        with Image.open(path) as im:
            score, h = sharpness(im), ahash(im)
        item = {"path": path, "t": round(i * every_s, 1), "sharpness": round(score, 1), "hash": h}
        if last_hash is not None and bin(h ^ last_hash).count("1") < SAME_SCENE_BITS:
            if score > kept[-1]["sharpness"]:
                kept[-1] = item
        else:
            kept.append(item)
        last_hash = h

    best = sorted(sorted(kept, key=lambda k: -k["sharpness"])[:max_frames], key=lambda k: k["t"])
    frames = []
    for n, k in enumerate(best, 1):
        name = f"frame-{n:04d}.jpg"
        with Image.open(k["path"]) as im:
            im.convert("RGB").save(out / name, "JPEG", quality=88)  # re-encode: no metadata carried over
        frames.append({"file": name, "t": k["t"], "sharpness": k["sharpness"]})
    shutil.rmtree(raw)

    audio = None
    if has_audio:
        wav = out / "audio.wav"
        r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
                            "-vn", "-ac", "1", "-ar", "16000", str(wav)])
        audio = wav.name if r.returncode == 0 else None

    result = {"video": str(video), "duration_s": duration, "every_s": every_s, "frames": frames, "audio": audio,
              "transcript": None, "transcript_error": None}
    if audio and speech.asr_url():
        try:  # the frames are still worth having when speech recognition is down
            said = speech.transcribe(out / audio, speech.asr_url(), names)
            (out / "transcript.json").write_text(json.dumps(said, indent=1, ensure_ascii=False) + "\n")
            result["transcript"] = "transcript.json"
        except (OSError, ValueError, KeyError) as exc:
            result["transcript_error"] = f"{type(exc).__name__}: {exc}"
    (out / "frames.json").write_text(json.dumps(result, indent=1) + "\n")
    return result
