"""Command line: `garden <command> <garden-folder>`.

  check    validate the garden files, list any problems (exit 1 if there are some)
  build    render the website (default output: <garden>/site)
  today    print what to do, as plain text (for chat bots and terminals)
  weather  refresh the cached forecast
  keys     list the `did:` keys a log entry can use to mark work as done
  frames   pull sharp, distinct frames out of a video: garden frames VIDEO --out DIR
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import tasks as tasks_mod
from . import weather as weather_mod
from .model import GardenError, load_garden
from .site import build


def cmd_check(garden) -> int:
    if not garden.problems:
        print(f"✓ {garden.name}: {len(garden.plants)} plants, {len(garden.plans)} plans, no problems")
        return 0
    print(f"{len(garden.problems)} problem(s) in {garden.root}:")
    for msg in garden.problems:
        print(f"  - {msg}")
    return 1


def today_text(garden, minutes: int | None = None, offline: bool = False) -> str:
    """The day's plan as plain text (terminal and chat bots)."""
    forecast = weather_mod.load(garden, allow_fetch=not offline)
    tasks = tasks_mod.all_tasks(garden, forecast)
    today = garden.today()
    lines = [f"{garden.name} — {today:%A %B} {today.day}"]
    for d in forecast.window(today, 3):
        lines.append(f"  {d.date:%a}  {d.emoji} {d.high:.0f}/{d.low:.0f}°F  rain {d.rain_in:.2f} in ({d.rain_chance}%)")
    if forecast.error:
        lines.append(f"  ({forecast.error})")
    if minutes:
        chosen = tasks_mod.plan_session(tasks, minutes, today, tasks_mod.LOOKAHEAD_DAYS if minutes > 60 else 7)
        lines.append(f"\nWith {minutes} minutes:")
    else:
        chosen = tasks
        lines.append("\nEverything on the list:")
    for t in chosen:
        lines.append(f"  {t.emoji} {t.title}  [{t.minutes} min, {t.when(today)}]  (key: {t.key})")
        lines.append(f"      {t.why}")
    if not chosen:
        lines.append("  Nothing pressing. Enjoy the garden. 🌼")
    return "\n".join(lines)


def cmd_today(garden, minutes: int | None, offline: bool) -> int:
    print(today_text(garden, minutes, offline))
    return 0


def cmd_frames(video: Path, out: Path, every: float, max_frames: int) -> int:
    from .video import extract_frames

    result = extract_frames(video, out, every_s=every, max_frames=max_frames)
    print(f"kept {len(result['frames'])} frames from {result['duration_s']:.0f}s of video -> {out}")
    for f in result["frames"]:
        print(f"  t={f['t']:6.1f}s  sharpness={f['sharpness']:7.1f}  {f['file']}")
    if result.get("audio"):
        print(f"audio: {result['audio']}")
    return 0


def cmd_keys(garden) -> int:
    print("Care keys (per plant):")
    for p in garden.plants:
        keys = [c.key for c in tasks_mod._care_for(garden, p)]
        if keys:
            print(f"  {p.id}: {', '.join(keys)}")
    print("Seasonal chore keys:")
    for c in garden.region.chores:
        print(f"  {c.key}: {c.title}")
    print("Plus any task key shown by `garden today` (check-<issue>, buy-/plant-/sow- plan steps, walkaround).")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="garden", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["check", "build", "today", "weather", "keys", "frames"])
    ap.add_argument("garden", type=Path, help="garden folder (holds garden.yaml); for frames, the video file")
    ap.add_argument("--out", type=Path, help="build: output folder (default <garden>/site)")
    ap.add_argument("--minutes", type=int, help="today: plan for this many minutes")
    ap.add_argument("--offline", action="store_true", help="never fetch weather; use the saved forecast")
    ap.add_argument("--every", type=float, default=1.0, help="frames: seconds between sampled frames")
    ap.add_argument("--max-frames", type=int, default=40, help="frames: keep at most this many")
    args = ap.parse_args(argv)

    if args.command == "frames":
        if not args.out:
            ap.error("frames needs --out DIR")
        return cmd_frames(args.garden, args.out, args.every, args.max_frames)

    try:
        garden = load_garden(args.garden)
    except GardenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "check":
        return cmd_check(garden)
    if args.command == "weather":
        print(f"saved {weather_mod.refresh(garden)}")
        return 0
    if args.command == "today":
        return cmd_today(garden, args.minutes, args.offline)
    if args.command == "keys":
        return cmd_keys(garden)
    if garden.problems:
        cmd_check(garden)
        print("(building anyway)")
    out = build(garden, args.out or garden.root / "site", allow_fetch=not args.offline)
    print(f"built {out}/index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
