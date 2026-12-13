"""Render the garden as a small static website.

Pages:
  index.html          status: needs attention, the bed map, every plant, the week's weather
  today.html          "I have N minutes": plans for 15 min / the usual half hour / a big morning
  season.html         season plans on the bed grid, dated steps, the region's calendar and climate
  log.html            everything logged, newest first
  plants/<id>.html    one plant: status, issues, care, photo timeline

No JavaScript and no outside requests, so the folder works from disk, on
GitHub Pages, or behind a strict Content-Security-Policy.
"""

from __future__ import annotations

import calendar
import datetime as dt
import shutil
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import faces
from . import tasks as tasks_mod
from . import weather as weather_mod
from .model import CELL_RE, STATUSES, Area, Garden, Plant

TEMPLATES = Path(__file__).parent / "templates"
STATIC = Path(__file__).parent / "static"
THUMB_PX = 640
FULL_PX = 1600


@dataclass
class Cell:
    label: str
    plant: Plant | None = None
    crop_id: str = ""
    emoji: str = ""
    name: str = ""
    status: str = ""
    note: str = ""


def grid_for(area: Area, placements: list[tuple[list[str], str, str, str, str, Plant | None]]) -> list[list[Cell]]:
    """placements: (cells, crop_id, emoji, name, status, plant)."""
    rows = [[Cell(label=f"{c}{r}") for c in area.col_letters()] for r in range(1, area.rows + 1)]
    for cells, crop_id, emoji, name, status, plant in placements:
        for cell in cells:
            m = CELL_RE.match(str(cell))
            if not m:
                continue
            col, row = ord(m.group(1)) - ord("A"), int(m.group(2)) - 1
            if 0 <= row < area.rows and 0 <= col < area.cols:
                rows[row][col] = Cell(label=cell, plant=plant, crop_id=crop_id, emoji=emoji, name=name, status=status)
    return rows


def plant_grid(garden: Garden, area: Area) -> list[list[Cell]]:
    placements = []
    for p in garden.plants_in(area.id):
        if p.status == "done":
            continue
        crop = garden.crop(p.crop)
        placements.append((p.cells, p.crop, crop.emoji, p.name, p.status, p))
    return grid_for(area, placements)


def plan_grid(garden: Garden, plan) -> list[list[Cell]] | None:
    area = garden.area(plan.area)
    if area is None or not area.has_grid:
        return None
    placements = []
    for pp in plan.plantings:
        crop = garden.crop(pp.crop)
        name = f"{pp.variety} ({crop.name})" if pp.variety else crop.name
        placements.append((pp.cells, pp.crop, crop.emoji, name, "planned", None))
    return grid_for(area, placements)


def plan_steps(garden: Garden) -> list[dict]:
    """Every dated step in non-archived plans, for the season timeline."""
    steps = []
    for plan in garden.plans:
        if plan.status == "archived":
            continue
        for pp in plan.plantings:
            crop = garden.crop(pp.crop)
            what = f"{pp.variety} {crop.name.lower()}".strip() if pp.variety else crop.name.lower()
            if pp.transplant:
                if pp.source == "seed" and crop.sow_indoors_weeks:
                    steps.append({"date": pp.transplant - dt.timedelta(weeks=crop.sow_indoors_weeks), "emoji": "🫘", "text": f"Start {what} seeds indoors", "plan": plan.name})
                elif pp.source == "start":
                    steps.append({"date": pp.transplant - dt.timedelta(days=7), "emoji": "🛒", "text": f"Buy {what} starts", "plan": plan.name})
                verb = "Sow" if pp.source == "direct" else "Plant out"
                steps.append({"date": pp.transplant, "emoji": crop.emoji, "text": f"{verb} {what} in {', '.join(pp.cells)}", "plan": plan.name})
                if crop.days_to_harvest and crop.kind != "flower":
                    first = pp.transplant + dt.timedelta(days=int(crop.days_to_harvest[0]))
                    steps.append({"date": first, "emoji": "🧺", "text": f"First {what} harvest, roughly", "plan": plan.name})
            if pp.remove:
                steps.append({"date": pp.remove, "emoji": "🧹", "text": f"Pull {what} from {', '.join(pp.cells)}", "plan": plan.name})
    return sorted(steps, key=lambda s: s["date"])


def _photo_out(garden: Garden, rel: str, out: Path) -> dict:
    """Copy one photo as a thumbnail and a full-size version, without EXIF (no GPS in the output)."""
    src = garden.root / rel
    stem = rel.replace("/", "_").rsplit(".", 1)[0]
    thumb, full = f"photos/{stem}-thumb.jpg", f"photos/{stem}.jpg"
    (out / "photos").mkdir(parents=True, exist_ok=True)
    if not (out / thumb).exists():
        try:
            from PIL import Image, ImageOps

            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                big = im.copy()
                big.thumbnail((FULL_PX, FULL_PX))
                big.save(out / full, "JPEG", quality=85)
                im.thumbnail((THUMB_PX, THUMB_PX))
                im.save(out / thumb, "JPEG", quality=80)
        except Exception:  # unreadable image or no Pillow: copy as-is
            shutil.copyfile(src, out / full)
            shutil.copyfile(src, out / thumb)
    return {"thumb": thumb, "full": full}


def build(garden: Garden, out: Path, allow_fetch: bool = True) -> Path:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / "plants").mkdir(parents=True)
    shutil.copytree(STATIC, out / "static")

    today = garden.today()
    forecast = weather_mod.load(garden, allow_fetch=allow_fetch)
    all_tasks = tasks_mod.all_tasks(garden, forecast)
    sessions = tasks_mod.sessions(garden, all_tasks)

    photos: dict[str, dict] = {}
    rels = [rel for p in garden.plants for _, rel in p.photos] + [rel for e in garden.log for rel in e.photos]
    for rel in rels:
        if (garden.root / rel).exists():
            photos[rel] = _photo_out(garden, rel, out)

    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    env.filters["nice"] = lambda d: f"{d:%a %b} {d.day}" if d else ""
    env.filters["short"] = lambda d: f"{d:%b} {d.day}" if d else ""

    def days_ago(d):
        if d is None:
            return "never"
        n = (today - d).days
        return "today" if n == 0 else "yesterday" if n == 1 else f"{n} days ago"

    env.filters["ago"] = days_ago
    env.globals["icon"] = lambda crop_id, status, size=48, label="": faces.icon(garden.crop(crop_id), status, size, label)
    env.globals["sun"] = faces.sun
    attention = [p for p in garden.plants if p.status in ("struggling", "watch") or p.open_issues]
    attention.sort(key=lambda p: (list(STATUSES).index(p.status) * -1, p.name))
    counts = {s: sum(1 for p in garden.plants if p.status == s) for s in STATUSES}
    log = sorted(
        [(e, p) for p in garden.plants for e in p.log] + [(e, None) for e in garden.log],
        key=lambda x: x[0].date,
        reverse=True,
    )
    worried = counts["struggling"] + counts["watch"]
    mood = "thriving" if worried == 0 else "ok" if counts["struggling"] == 0 else "watch"
    hugs = counts["struggling"]
    cheer = (
        "Everyone's happy today!" if worried == 0
        else f"Mostly happy! {hugs} plant{'s' if hugs != 1 else ''} could use a hug." if hugs
        else f"Doing nicely. {worried} to keep an eye on."
    )
    month_names = list(calendar.month_name)

    ctx = dict(
        g=garden,
        today=today,
        statuses=STATUSES,
        forecast=forecast,
        week=forecast.window(today, 7),
        tasks=all_tasks,
        sessions=sessions,
        attention=attention,
        mood=mood,
        cheer=cheer,
        counts=counts,
        photos=photos,
        log=log,
        grids={a.id: plant_grid(garden, a) for a in garden.areas if a.has_grid},
        month_names=month_names,
        built_at=dt.datetime.now().strftime("%b %d %Y, %I:%M %p"),
    )

    def render(template: str, path: str, root: str = "", **extra):
        html = env.get_template(template).render(**ctx, root=root, page=template, **extra)
        (out / path).write_text(html)

    render("index.html", "index.html")
    render("today.html", "today.html")
    render(
        "season.html",
        "season.html",
        plans=[(plan, plan_grid(garden, plan)) for plan in garden.plans if plan.status != "archived"],
        steps=plan_steps(garden),
        chores_by_month={m: [c for c in garden.region.chores if m in c.months] for m in range(1, 13)},
    )
    render("log.html", "log.html")
    for p in garden.plants:
        plant_tasks = [t for t in all_tasks if p.id in t.plant_ids]
        render("plant.html", f"plants/{p.id}.html", root="../", p=p, crop=garden.crop(p.crop), plant_tasks=plant_tasks)
    return out
