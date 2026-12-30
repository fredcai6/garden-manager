"""Stage 1 of the video pipeline: turn a walk-around video into a handful of good frames.

    extract_frames(video, out_dir) ->
      out_dir/frame-0007.jpg ...   sharp, visually distinct frames (EXIF-free JPEGs)
      out_dir/frames.json          [{file, t, sharpness}], plus duration and audio path
      out_dir/sheet-1.jpg ...      the frames in order as labelled thumbnails, 20 to a sheet
      out_dir/audio.wav            16 kHz mono narration, if the video has sound
      out_dir/transcript.json      what was said and when (stage 2, speech.py), if GARDEN_ASR_URL is set

A voice note works too: it has no picture, so only the audio parts come out.

How frames are chosen, in plain terms: look at SAMPLES_PER_S frames a second;
split the video into equal time slots, no more than `max_frames` of them, and
keep the sharpest frame of each slot, so every part of the walk is covered; then
skip a frame that looks nearly the same as the one kept before it. Sharpness is
judged on the sharpest patches of the picture, not the whole of it: a close-up of a
leaf has a blurred background, and it's the most useful kind of frame there is.
Deciding which plant each frame shows is the next stage's job (see
docs/video-pipeline.md).

ffmpeg comes from the imageio-ffmpeg package (`uv sync --extra bot`), or a
system ffmpeg on PATH.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageStat

from . import speech

HASH_SIZE = 8
SAME_SCENE_BITS = 10  # of 64: frames closer than this count as the same view
SAMPLES_PER_S = 4
SHEET = 20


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
    """Edge detail in the sharpest eighth of the picture, on an 8 x 8 grid of patches."""
    small = im.convert("L")
    small.thumbnail((640, 640))
    edges = small.filter(ImageFilter.FIND_EDGES)
    w, h = edges.width // 8, edges.height // 8
    patches = [ImageStat.Stat(edges.crop((x * w, y * h, (x + 1) * w, (y + 1) * h))).var[0]
               for x in range(8) for y in range(8)]
    return sum(sorted(patches)[-8:]) / 8


def contact_sheets(out: Path, frames: list[dict]) -> list[str]:
    names = []
    for n, start in enumerate(range(0, len(frames), SHEET), 1):
        thumbs = []
        for f in frames[start : start + SHEET]:
            with Image.open(out / f["file"]) as im:
                im.thumbnail((380, 380))
                ImageDraw.Draw(im).text((6, 4), f"{f['file'][6:10]}  {f['t']:.0f}s", fill="yellow",
                                        stroke_width=2, stroke_fill="black", font_size=22)
                thumbs.append(im.copy())
        w, h = max(t.width for t in thumbs), max(t.height for t in thumbs)
        cols = 7 if h > w else 4
        sheet = Image.new("RGB", (w * min(cols, len(thumbs)), h * -(-len(thumbs) // cols)))
        for i, t in enumerate(thumbs):
            sheet.paste(t, (i % cols * w, i // cols * h))
        sheet.save(out / f"sheet-{n}.jpg", "JPEG", quality=85)
        names.append(f"sheet-{n}.jpg")
    return names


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
    for old in [*out.glob("frame-*.jpg"), *out.glob("sheet-*.jpg"), *out.glob("transcript.json")]:
        old.unlink()  # from an earlier run on the same clip
    ffmpeg = ffmpeg_exe()
    duration, has_audio, has_video = _probe(ffmpeg, video)

    raw = out / "_raw"
    raw.mkdir(exist_ok=True)
    if has_video:
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
             "-vf", f"fps={SAMPLES_PER_S},scale='min(1600,iw)':-2", "-q:v", "3", str(raw / "s-%05d.jpg")],
            check=True,
        )

    slot_s = max(every_s, duration / max_frames)
    slots: dict[int, dict] = {}
    for i, path in enumerate(sorted(raw.glob("s-*.jpg"))):
        t = i / SAMPLES_PER_S
        with Image.open(path) as im:
            item = {"path": path, "t": round(t, 2), "sharpness": round(sharpness(im), 1), "hash": ahash(im)}
        slot = min(int(t / slot_s), max_frames - 1)
        if slot not in slots or item["sharpness"] > slots[slot]["sharpness"]:
            slots[slot] = item
    best: list[dict] = []
    for item in slots.values():
        if best and bin(item["hash"] ^ best[-1]["hash"]).count("1") < SAME_SCENE_BITS:
            if item["sharpness"] > best[-1]["sharpness"] * 1.2:
                best[-1] = item
        else:
            best.append(item)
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

    result = {"video": str(video), "duration_s": duration, "every_s": every_s, "frames": frames, "sheets": contact_sheets(out, frames), "audio": audio,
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
