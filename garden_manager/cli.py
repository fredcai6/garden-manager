"""Command line: `garden <command> <garden-folder>`.

  check    validate the garden files, list any problems (exit 1 if there are some)
  build    render the website (default output: <garden>/site)
  today    print what to do, as plain text (for chat bots and terminals)
  weather  refresh the cached forecast
  keys     list the `did:` keys a log entry can use to mark work as done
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


def cmd_today(garden, minutes: int | None, offline: bool) -> int:
    forecast = weather_mod.load(garden, allow_fetch=not offline)
    tasks = tasks_mod.all_tasks(garden, forecast)
    today = garden.today()
    print(f"{garden.name} — {today:%A %B} {today.day}")
    for d in forecast.window(today, 3):
        print(f"  {d.date:%a}  {d.emoji} {d.high:.0f}/{d.low:.0f}°F  rain {d.rain_in:.2f} in ({d.rain_chance}%)")
    if forecast.error:
        print(f"  ({forecast.error})")
    if minutes:
        chosen = tasks_mod.plan_session(tasks, minutes, today, tasks_mod.LOOKAHEAD_DAYS if minutes > 60 else 7)
        print(f"\nWith {minutes} minutes:")
    else:
        chosen = tasks
        print("\nEverything on the list:")
    for t in chosen:
        print(f"  {t.emoji} {t.title}  [{t.minutes} min, {t.when(today)}]  (key: {t.key})")
        print(f"      {t.why}")
    if not chosen:
        print("  Nothing pressing. Enjoy the garden. 🌼")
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
    ap.add_argument("command", choices=["check", "build", "today", "weather", "keys"])
    ap.add_argument("garden", type=Path, help="garden folder (holds garden.yaml)")
    ap.add_argument("--out", type=Path, help="build: output folder (default <garden>/site)")
    ap.add_argument("--minutes", type=int, help="today: plan for this many minutes")
    ap.add_argument("--offline", action="store_true", help="never fetch weather; use the saved forecast")
    args = ap.parse_args(argv)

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
