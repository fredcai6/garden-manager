"""Load a garden folder into plain Python objects.

A garden folder holds:

    garden.yaml          the place: location, time budget, areas (beds, pots)
    plants/<id>.yaml     one file per plant, with its status, issues and an append-only log
    plans/<id>.yaml      season plans: what goes where, and when
    weather/forecast.json  cached forecast (written by `garden weather`)
    photos/...           photos referenced from plant logs
    knowledge/           optional extra crops/regions that override the built-in library

Everything is read-only here. Agents and people edit the YAML; this module
validates it and hands back objects. See docs/data-format.md for the schema.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PACKAGE_DIR = Path(__file__).parent
BUILTIN_KNOWLEDGE = PACKAGE_DIR / "knowledge"

# status -> (emoji, label). Order is "how worried should I be", best first.
STATUSES: dict[str, tuple[str, str]] = {
    "thriving": ("🌟", "Thriving"),
    "ok": ("🙂", "Doing fine"),
    "watch": ("👀", "Keep an eye on it"),
    "struggling": ("🆘", "Struggling"),
    "dormant": ("😴", "Resting for winter"),
    "planned": ("📝", "Planned"),
    "done": ("🏁", "Finished"),
}
ACTIVE_STATUSES = {"thriving", "ok", "watch", "struggling", "dormant"}
ISSUE_STATUSES = {"open", "resolved"}
PLAN_STATUSES = {"draft", "active", "archived"}
CELL_RE = re.compile(r"^([A-Z])(\d+)$")


class GardenError(Exception):
    """Raised when the garden folder cannot be loaded at all."""


# --------------------------------------------------------------------------- knowledge


@dataclass
class CareItem:
    key: str
    title: str
    every_days: int
    minutes: int = 10
    months: list[int] = field(default_factory=lambda: list(range(1, 13)))
    why: str = ""
    priority: int = 2


@dataclass
class Crop:
    id: str
    name: str
    emoji: str = "🌱"
    kind: str = "annual"  # annual | perennial | tree | shrub | flower
    height_ft: list[float] = field(default_factory=list)
    spacing_in: int | None = None
    days_to_harvest: list[int] = field(default_factory=list)
    sow_indoors_weeks: int | None = None  # weeks before transplant
    companions: list[str] = field(default_factory=list)
    care: list[CareItem] = field(default_factory=list)
    problems: list[dict[str, str]] = field(default_factory=list)
    notes: str = ""
    icon: dict[str, str] = field(default_factory=dict)  # {shape, color, accent}; see faces.py


@dataclass
class Chore:
    key: str
    title: str
    months: list[int]
    minutes: int = 30
    why: str = ""
    applies_to: list[str] = field(default_factory=list)  # crop ids or area kinds; empty = always
    priority: int = 2


@dataclass
class Region:
    id: str
    name: str
    summary: str = ""
    climate: list[dict[str, Any]] = field(default_factory=list)  # 12 rows: month, high, low, rain_in
    notes: list[str] = field(default_factory=list)
    chores: list[Chore] = field(default_factory=list)
    outlook_links: list[dict[str, str]] = field(default_factory=list)


# --------------------------------------------------------------------------- garden


@dataclass
class Area:
    id: str
    name: str
    kind: str  # bed | pots | ground
    cols: int = 0
    rows: int = 0
    size_ft: list[float] = field(default_factory=list)
    top_label: str = ""
    bottom_label: str = ""
    notes: str = ""

    @property
    def has_grid(self) -> bool:
        return self.cols > 0 and self.rows > 0

    def col_letters(self) -> list[str]:
        return [chr(ord("A") + i) for i in range(self.cols)]


@dataclass
class Issue:
    id: str
    title: str
    opened: dt.date
    status: str = "open"
    next_check: dt.date | None = None
    closed: dt.date | None = None
    notes: str = ""
    suspects: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)


@dataclass
class LogEntry:
    date: dt.date
    note: str
    photos: list[str] = field(default_factory=list)
    did: list[str] = field(default_factory=list)
    status: str | None = None
    plants: list[str] = field(default_factory=list)  # garden log only: which plants it was about


@dataclass
class Todo:
    """A one-off job (repot the kumquat, fix the barrel drainage)."""

    key: str
    title: str
    why: str = ""
    minutes: int = 30
    priority: int = 2
    not_before: dt.date | None = None  # hidden until this date
    due: dt.date | None = None
    plants: list[str] = field(default_factory=list)


@dataclass
class Plant:
    id: str
    name: str
    crop: str
    area: str
    status: str
    summary: str = ""
    variety: str = ""
    cells: list[str] = field(default_factory=list)
    planted: str = ""  # free text on purpose: "2025-03", "spring 2024", "?"
    position_note: str = ""
    care: list[dict[str, Any]] = field(default_factory=list)  # overrides of crop care
    issues: list[Issue] = field(default_factory=list)
    log: list[LogEntry] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    @property
    def open_issues(self) -> list[Issue]:
        return [i for i in self.issues if i.status == "open"]

    @property
    def last_seen(self) -> dt.date | None:
        return max((e.date for e in self.log), default=None)

    def last_did(self, key: str) -> dt.date | None:
        return max((e.date for e in self.log if key in e.did), default=None)

    @property
    def photos(self) -> list[tuple[dt.date, str]]:
        return [(e.date, p) for e in sorted(self.log, key=lambda e: e.date) for p in e.photos]


@dataclass
class PlannedPlanting:
    crop: str
    cells: list[str]
    variety: str = ""
    source: str = "start"  # start (buy a nursery start) | seed (start indoors) | direct (sow in the bed)
    transplant: dt.date | None = None
    remove: dt.date | None = None
    notes: str = ""


@dataclass
class Plan:
    id: str
    name: str
    area: str
    status: str
    starts: dt.date | None = None
    ends: dt.date | None = None
    notes: str = ""
    plantings: list[PlannedPlanting] = field(default_factory=list)


@dataclass
class Garden:
    root: Path
    name: str
    tagline: str
    location: dict[str, Any]
    region: Region
    time_budget: dict[str, Any]
    areas: list[Area]
    plants: list[Plant]
    plans: list[Plan]
    crops: dict[str, Crop]
    questions: list[str]
    log: list[LogEntry] = field(default_factory=list)  # garden-wide log (log.yaml)
    todos: list[Todo] = field(default_factory=list)  # one-off jobs (todo.yaml)
    routines: list[CareItem] = field(default_factory=list)  # garden-wide recurring jobs (weeding)
    freeze_today: dt.date | None = None
    weather_source: str = "open-meteo"  # open-meteo | file
    problems: list[str] = field(default_factory=list)  # validation messages

    def area(self, area_id: str) -> Area | None:
        return next((a for a in self.areas if a.id == area_id), None)

    def plant(self, plant_id: str) -> Plant | None:
        return next((p for p in self.plants if p.id == plant_id), None)

    def crop(self, crop_id: str) -> Crop:
        return self.crops.get(crop_id) or Crop(id=crop_id, name=crop_id.title())

    def plants_in(self, area_id: str) -> list[Plant]:
        return [p for p in self.plants if p.area == area_id]

    def last_did(self, key: str, plant: Plant | None = None) -> dt.date | None:
        """When `key` was last logged as done: in a plant's log or in the garden log.
        With `plant`, garden-log entries count only if they name that plant or no plant."""
        dates = []
        for p in [plant] if plant else self.plants:
            if (d := p.last_did(key)) is not None:
                dates.append(d)
        for e in self.log:
            if key in e.did and (plant is None or not e.plants or plant.id in e.plants):
                dates.append(e.date)
        return max(dates, default=None)

    def today(self) -> dt.date:
        return self.freeze_today or dt.date.today()


# --------------------------------------------------------------------------- loading helpers


def _read_yaml(path: Path) -> Any:
    try:
        with path.open() as f:
            return yaml.safe_load(f) or {}
    except yaml.YAMLError as exc:
        raise GardenError(f"{path}: not valid YAML: {exc}") from exc


def _date(value: Any, where: str, problems: list[str]) -> dt.date | None:
    if value in (None, "", "?"):
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        problems.append(f"{where}: '{value}' is not a date (use YYYY-MM-DD)")
        return None


def _list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _care_item(raw: dict[str, Any]) -> CareItem:
    return CareItem(
        key=raw["key"],
        title=raw.get("title", raw["key"].replace("-", " ").capitalize()),
        every_days=int(raw.get("every_days", 30)),
        minutes=int(raw.get("minutes", 10)),
        months=[int(m) for m in raw.get("months", range(1, 13))],
        why=raw.get("why", ""),
        priority=int(raw.get("priority", 2)),
    )


def load_crops(dirs: list[Path]) -> dict[str, Crop]:
    """Later directories override earlier ones, crop by crop."""
    crops: dict[str, Crop] = {}
    for d in dirs:
        for path in sorted((d / "crops").glob("*.yaml")) if (d / "crops").is_dir() else []:
            raw = _read_yaml(path)
            cid = raw.get("id", path.stem)
            crops[cid] = Crop(
                id=cid,
                name=raw.get("name", cid.title()),
                emoji=raw.get("emoji", "🌱"),
                kind=raw.get("kind", "annual"),
                height_ft=_list(raw.get("height_ft")),
                spacing_in=raw.get("spacing_in"),
                days_to_harvest=_list(raw.get("days_to_harvest")),
                sow_indoors_weeks=raw.get("sow_indoors_weeks"),
                companions=_list(raw.get("companions")),
                care=[_care_item(c) for c in _list(raw.get("care"))],
                problems=_list(raw.get("problems")),
                notes=raw.get("notes", ""),
                icon=raw.get("icon") or {},
            )
    return crops


def load_region(region_id: str, dirs: list[Path]) -> Region:
    path = None
    for d in dirs:
        candidate = d / "regions" / f"{region_id}.yaml"
        if candidate.exists():
            path = candidate  # later dirs win
    if path is None:
        raise GardenError(f"region '{region_id}' not found in {[str(d) for d in dirs]}")
    raw = _read_yaml(path)
    return Region(
        id=region_id,
        name=raw.get("name", region_id),
        summary=raw.get("summary", ""),
        climate=_list(raw.get("climate")),
        notes=_list(raw.get("notes")),
        chores=[
            Chore(
                key=c["key"],
                title=c["title"],
                months=[int(m) for m in c["months"]],
                minutes=int(c.get("minutes", 30)),
                why=c.get("why", ""),
                applies_to=_list(c.get("applies_to")),
                priority=int(c.get("priority", 2)),
            )
            for c in _list(raw.get("chores"))
        ],
        outlook_links=_list(raw.get("outlook_links")),
    )


def _load_log(raw_entries: list, where: str, problems: list[str]) -> list[LogEntry]:
    log = []
    for i, rl in enumerate(raw_entries):
        lw = f"{where} log entry {i + 1}"
        d = _date(rl.get("date"), lw, problems)
        if d is None:
            problems.append(f"{lw}: missing date")
            continue
        entry = LogEntry(
            date=d,
            note=str(rl.get("note", "")).strip(),
            photos=_list(rl.get("photos")),
            did=_list(rl.get("did")),
            status=rl.get("status"),
            plants=_list(rl.get("plants")),
        )
        if entry.status and entry.status not in STATUSES:
            problems.append(f"{lw}: status '{entry.status}' is not one of {list(STATUSES)}")
        log.append(entry)
    return log


def _load_plant(path: Path, problems: list[str]) -> Plant:
    raw = _read_yaml(path)
    where = path.name
    pid = raw.get("id", path.stem)
    if pid != path.stem:
        problems.append(f"{where}: id '{pid}' should match the file name '{path.stem}'")
    issues = []
    for i, ri in enumerate(_list(raw.get("issues"))):
        iw = f"{where} issue {i + 1}"
        issue = Issue(
            id=ri.get("id", f"{pid}-issue-{i + 1}"),
            title=ri.get("title", "(untitled issue)"),
            opened=_date(ri.get("opened"), iw, problems) or dt.date.min,
            status=ri.get("status", "open"),
            next_check=_date(ri.get("next_check"), iw, problems),
            closed=_date(ri.get("closed"), iw, problems),
            notes=ri.get("notes", ""),
            suspects=_list(ri.get("suspects")),
            actions=_list(ri.get("actions")),
        )
        if issue.status not in ISSUE_STATUSES:
            problems.append(f"{iw}: status '{issue.status}' should be one of {sorted(ISSUE_STATUSES)}")
        issues.append(issue)
    log = _load_log(_list(raw.get("log")), where, problems)
    plant = Plant(
        id=pid,
        name=raw.get("name", pid),
        crop=raw.get("crop", pid),
        area=raw.get("area", ""),
        status=raw.get("status", "ok"),
        summary=str(raw.get("summary", "")).strip(),
        variety=raw.get("variety", "") or "",
        cells=_list(raw.get("cells")),
        planted=str(raw.get("planted", "") or ""),
        position_note=raw.get("position_note", ""),
        care=_list(raw.get("care")),
        issues=issues,
        log=log,
    )
    if plant.status not in STATUSES:
        problems.append(f"{where}: status '{plant.status}' is not one of {list(STATUSES)}")
    return plant


def _load_plan(path: Path, problems: list[str]) -> Plan:
    raw = _read_yaml(path)
    where = path.name
    plantings = []
    for i, rp in enumerate(_list(raw.get("plantings"))):
        pw = f"{where} planting {i + 1}"
        plantings.append(
            PlannedPlanting(
                crop=rp.get("crop", "?"),
                cells=_list(rp.get("cells")),
                variety=rp.get("variety", "") or "",
                source=rp.get("source", "start"),
                transplant=_date(rp.get("transplant"), pw, problems),
                remove=_date(rp.get("remove"), pw, problems),
                notes=rp.get("notes", ""),
            )
        )
    plan = Plan(
        id=raw.get("id", path.stem),
        name=raw.get("name", path.stem),
        area=raw.get("area", ""),
        status=raw.get("status", "draft"),
        starts=_date(raw.get("starts"), where, problems),
        ends=_date(raw.get("ends"), where, problems),
        notes=str(raw.get("notes", "")).strip(),
        plantings=plantings,
    )
    if plan.status not in PLAN_STATUSES:
        problems.append(f"{where}: status '{plan.status}' should be one of {sorted(PLAN_STATUSES)}")
    return plan


def _check_cells(owner: str, cells: list[str], area: Area | None, problems: list[str]) -> None:
    if not cells:
        return
    if area is None or not area.has_grid:
        problems.append(f"{owner}: has cells {cells} but its area has no grid")
        return
    for c in cells:
        m = CELL_RE.match(str(c))
        if not m:
            problems.append(f"{owner}: cell '{c}' should look like A1 (column letter, row number)")
            continue
        col = ord(m.group(1)) - ord("A")
        row = int(m.group(2))
        if col >= area.cols or not 1 <= row <= area.rows:
            problems.append(f"{owner}: cell '{c}' is outside {area.id} ({area.cols} cols x {area.rows} rows)")


# --------------------------------------------------------------------------- entry point


def load_garden(root: str | Path) -> Garden:
    root = Path(root).resolve()
    gfile = root / "garden.yaml"
    if not gfile.exists():
        raise GardenError(f"{root} has no garden.yaml")
    raw = _read_yaml(gfile)
    problems: list[str] = []

    knowledge_dirs = [BUILTIN_KNOWLEDGE]
    if (root / "knowledge").is_dir():
        knowledge_dirs.append(root / "knowledge")
    crops = load_crops(knowledge_dirs)
    region = load_region(raw.get("region", "socal-coastal"), knowledge_dirs)

    areas = []
    for ra in _list(raw.get("areas")):
        grid = ra.get("grid") or {}
        areas.append(
            Area(
                id=ra["id"],
                name=ra.get("name", ra["id"]),
                kind=ra.get("kind", "ground"),
                cols=int(grid.get("cols", 0)),
                rows=int(grid.get("rows", 0)),
                size_ft=_list(ra.get("size_ft")),
                top_label=grid.get("top_label", ""),
                bottom_label=grid.get("bottom_label", ""),
                notes=str(ra.get("notes", "")).strip(),
            )
        )
    area_ids = {a.id for a in areas}

    plants = [_load_plant(p, problems) for p in sorted((root / "plants").glob("*.yaml"))]
    plans = [_load_plan(p, problems) for p in sorted((root / "plans").glob("*.yaml"))]

    garden_log = _load_log(_list(_read_yaml(root / "log.yaml").get("log")) if (root / "log.yaml").exists() else [], "log.yaml", problems)
    todos = []
    if (root / "todo.yaml").exists():
        for i, rt in enumerate(_list(_read_yaml(root / "todo.yaml").get("todo"))):
            tw = f"todo.yaml item {i + 1}"
            if "key" not in rt or "title" not in rt:
                problems.append(f"{tw}: needs a key and a title")
                continue
            todos.append(
                Todo(
                    key=rt["key"],
                    title=rt["title"],
                    why=str(rt.get("why", "")).strip(),
                    minutes=int(rt.get("minutes", 30)),
                    priority=int(rt.get("priority", 2)),
                    not_before=_date(rt.get("not_before"), tw, problems),
                    due=_date(rt.get("due"), tw, problems),
                    plants=_list(rt.get("plants")),
                )
            )

    garden = Garden(
        root=root,
        name=raw.get("name", root.name),
        tagline=raw.get("tagline", ""),
        location=raw.get("location", {}),
        region=region,
        time_budget=raw.get("time_budget", {}),
        areas=areas,
        plants=plants,
        plans=plans,
        crops=crops,
        questions=_list(raw.get("questions")),
        log=garden_log,
        todos=todos,
        routines=[_care_item(r) for r in _list(raw.get("routines"))],
        freeze_today=_date(raw.get("freeze_today"), "garden.yaml freeze_today", problems),
        weather_source=raw.get("weather_source", "open-meteo"),
        problems=problems,
    )

    # cross-file checks
    for p in plants:
        if p.area not in area_ids:
            problems.append(f"plants/{p.id}.yaml: area '{p.area}' is not defined in garden.yaml")
        if p.crop not in crops:
            problems.append(f"plants/{p.id}.yaml: crop '{p.crop}' is not in the knowledge library (add knowledge/crops/{p.crop}.yaml)")
        _check_cells(f"plants/{p.id}.yaml", p.cells, garden.area(p.area), problems)
        for _, photo in p.photos:
            if not (root / photo).exists():
                problems.append(f"plants/{p.id}.yaml: photo '{photo}' does not exist")
    plant_ids = {p.id for p in plants}
    for e in garden_log:
        for pid in e.plants:
            if pid not in plant_ids:
                problems.append(f"log.yaml {e.date}: plant '{pid}' does not exist")
        for photo in e.photos:
            if not (root / photo).exists():
                problems.append(f"log.yaml {e.date}: photo '{photo}' does not exist")
    seen_keys = set()
    for t in todos:
        if t.key in seen_keys:
            problems.append(f"todo.yaml: key '{t.key}' is used twice")
        seen_keys.add(t.key)
        for pid in t.plants:
            if pid not in plant_ids:
                problems.append(f"todo.yaml {t.key}: plant '{pid}' does not exist")
    for plan in plans:
        if plan.area not in area_ids:
            problems.append(f"plans/{plan.id}.yaml: area '{plan.area}' is not defined in garden.yaml")
        for pp in plan.plantings:
            if pp.crop not in crops:
                problems.append(f"plans/{plan.id}.yaml: crop '{pp.crop}' is not in the knowledge library")
            _check_cells(f"plans/{plan.id}.yaml ({pp.crop})", pp.cells, garden.area(plan.area), problems)
    return garden
