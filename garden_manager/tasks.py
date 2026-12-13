"""Work out what needs doing, from the garden files and the forecast.

Five sources of tasks, each a small function:

  1. open issues whose next check date has come (or is close)
  2. routine care from the crop library (feeding, pruning...), using the plant
     logs to see when each was last done
  3. the region's seasonal chores (prune roses in January...)
  4. dated steps from season plans (buy starts, transplant)
  5. the forecast (rain coming: skip watering; heat: water the pots)

Plus a walk-around reminder for plants nobody has looked at in a while.

Nothing piles up. A care job that is three months overdue is still one task,
which says when it was last done. Missing a month of gardening should leave the
list about as long as it was, not three times longer.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field, replace

from .model import Chore, Garden, Plant, _care_item
from .weather import Forecast

LOOKAHEAD_DAYS = 21  # how far ahead the "big morning" plan looks
STALE_AFTER_DAYS = 21  # a plant not looked at for this long gets a walk-around check


@dataclass
class Task:
    key: str  # what to put in a log entry's `did:` list once done
    title: str
    why: str
    minutes: int
    priority: int  # 1 = do soon, 2 = normal, 3 = nice to have
    kind: str  # check | care | season | plan | weather
    due: dt.date | None = None
    plant_ids: list[str] = field(default_factory=list)

    @property
    def emoji(self) -> str:
        return {"todo": "📌", "routine": "🧹", "check": "🔍", "care": "🪴", "season": "📅", "plan": "🌱", "weather": "🌦️"}.get(self.kind, "✅")

    def sort_key(self, today: dt.date) -> tuple:
        due = self.due or today + dt.timedelta(days=LOOKAHEAD_DAYS)
        return (self.priority, due, self.title)

    def when(self, today: dt.date) -> str:
        if self.due is None:
            return ""
        if self.kind == "season" and self.due > today:
            return f"by {self.due:%b} {self.due.day}"
        delta = (self.due - today).days
        if delta < -1:
            return f"due {-delta} days ago"
        if delta == -1:
            return "due yesterday"
        if delta == 0:
            return "due today"
        if delta == 1:
            return "due tomorrow"
        return f"in {delta} days"


# --------------------------------------------------------------------------- sources


def issue_tasks(garden: Garden, today: dt.date) -> list[Task]:
    out = []
    for p in garden.plants:
        for issue in p.open_issues:
            key = f"check-{issue.id}"
            last_check = garden.last_did(key, p)
            started = last_check is not None and last_check >= issue.opened
            # A fresh issue nobody has acted on yet is due now; after that, at next_check.
            due = (issue.next_check or today) if started else min(issue.next_check or today, today)
            if (due - today).days > LOOKAHEAD_DAYS:
                continue
            first_action = issue.actions[0] if issue.actions else "look it over and log what you see"
            verb = "Check" if started else "Start on"
            out.append(
                Task(
                    key=key,
                    title=f"{verb} {p.name}: {issue.title[:1].lower() + issue.title[1:]}",
                    why=f"Open since {issue.opened:%b %d}. Next step: {first_action}",
                    minutes=10,
                    priority=1 if due <= today else 2,
                    kind="check",
                    due=due,
                    plant_ids=[p.id],
                )
            )
    return out


def _care_for(garden: Garden, plant: Plant):
    """The crop's care items, with the plant's own overrides applied."""
    items = {c.key: replace(c) for c in garden.crop(plant.crop).care}
    for override in plant.care:
        key = override.get("key")
        if key in items and override.get("skip"):
            del items[key]
        elif key in items:
            base = items[key]
            for attr in ("title", "every_days", "minutes", "months", "why", "priority"):
                if attr in override:
                    setattr(base, attr, override[attr])
        elif key:
            items[key] = _care_item(override)
    return items.values()


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def care_tasks(garden: Garden, today: dt.date) -> list[Task]:
    """Routine care that is due. The same job on several plants (feeding three
    tomatoes) becomes one task listing them all."""
    groups: dict[str, list] = {}
    for p in garden.plants:
        if not p.active or p.status == "dormant":
            continue
        for c in _care_for(garden, p):
            if today.month not in c.months:
                continue
            last = garden.last_did(c.key, p)
            # Never logged: count from when the plant was first logged, so a new
            # garden does not start with every job due at once.
            first_seen = min((e.date for e in p.log), default=None)
            base = last or first_seen
            due = max(base + dt.timedelta(days=c.every_days), today) if base and not last else (
                last + dt.timedelta(days=c.every_days) if last else today
            )
            if (due - today).days > LOOKAHEAD_DAYS:
                continue
            groups.setdefault(c.key, []).append((p, c, last, due))
    out = []
    for key, items in groups.items():
        items.sort(key=lambda x: x[3])
        plants = [x[0] for x in items]
        c = items[0][1]
        lasts = [x[2] for x in items]
        if all(lasts):
            last_text = f"Last done {min(lasts):%b %d}." if len(items) == 1 else f"Oldest was last done {min(lasts):%b %d}."
        elif any(lasts):
            last_text = "Some have no record of this yet."
        else:
            last_text = "No record of this yet: log it when you do it."
        out.append(
            Task(
                key=key,
                title=c.title.format(name=_names([p.name for p in plants])),
                why=f"{c.why} {last_text}".strip(),
                minutes=c.minutes + max(0, len(items) - 1) * max(2, c.minutes // 2),
                priority=c.priority,
                kind="care",
                due=items[0][3],
                plant_ids=[p.id for p in plants],
            )
        )
    return out


def _window_start(months: list[int], today: dt.date) -> dt.date:
    """First day of the current run of `months` that contains today (handles Dec->Jan)."""
    d = today.replace(day=1)
    for _ in range(12):
        prev = (d - dt.timedelta(days=1)).replace(day=1)
        if prev.month in months:
            d = prev
        else:
            break
    return d


def _window_end(months: list[int], today: dt.date) -> dt.date:
    """Last day of the current run of `months` that contains today."""
    d = today.replace(day=1)
    for _ in range(12):
        nxt = (d + dt.timedelta(days=32)).replace(day=1)
        if nxt.month in months:
            d = nxt
        else:
            return nxt - dt.timedelta(days=1)
    return d


def _chore_applies(chore: Chore, garden: Garden) -> list[str]:
    """Plant ids the chore is about, [] if it applies generally, None if not at all."""
    if not chore.applies_to:
        return []
    crops_here = {p.crop for p in garden.plants if p.active}
    crops_planned = {pp.crop for plan in garden.plans if plan.status != "archived" for pp in plan.plantings}
    kinds = {a.kind for a in garden.areas}
    targets = set(chore.applies_to)
    if not targets & (crops_here | crops_planned | kinds):
        return None  # type: ignore[return-value]
    return [p.id for p in garden.plants if p.active and p.crop in targets]


def chore_tasks(garden: Garden, today: dt.date) -> list[Task]:
    out = []
    for chore in garden.region.chores:
        if today.month not in chore.months:
            continue
        plant_ids = _chore_applies(chore, garden)
        if plant_ids is None:
            continue
        start = _window_start(chore.months, today)
        done = garden.last_did(chore.key)
        if done and done >= start:
            continue
        # due at the end of the window, so it reads as "sometime this month or next"
        due = _window_end(chore.months, today)
        out.append(
            Task(
                key=chore.key,
                title=chore.title,
                why=chore.why,
                minutes=chore.minutes,
                priority=chore.priority,
                kind="season",
                due=due,
                plant_ids=plant_ids,
            )
        )
    return out


def plan_tasks(garden: Garden, today: dt.date) -> list[Task]:
    out = []
    for plan in garden.plans:
        if plan.status == "archived":
            continue
        draft = " (draft plan)" if plan.status == "draft" else ""
        for pp in plan.plantings:
            if pp.transplant is None:
                continue
            crop = garden.crop(pp.crop)
            what = f"{pp.variety} {crop.name.lower()}".strip() if pp.variety else crop.name.lower()
            where = ", ".join(pp.cells)
            steps: list[tuple[dt.date, str, str, int, str]] = []
            if pp.source == "seed" and crop.sow_indoors_weeks:
                sow = pp.transplant - dt.timedelta(weeks=crop.sow_indoors_weeks)
                steps.append((sow, f"Start {what} seeds indoors", f"{crop.sow_indoors_weeks} weeks before planting out on {pp.transplant:%b %d}.", 20, "sow"))
            elif pp.source == "start":
                buy = pp.transplant - dt.timedelta(days=7)
                steps.append((buy, f"Buy {what} starts", f"Planting out {pp.transplant:%b %d}. A week of hardening off outside helps.", 30, "buy"))
            verb = "Sow" if pp.source == "direct" else "Plant out"
            steps.append((pp.transplant, f"{verb} {what} in {where}", f"From {plan.name}{draft}. {pp.notes}".strip(), 15, "plant"))
            if pp.remove:
                steps.append((pp.remove, f"Pull {what} from {where}", f"Makes room for the next crop in {plan.name}.", 10, "pull"))
            for due, title, why, minutes, verb_key in steps:
                if not -14 <= (due - today).days <= LOOKAHEAD_DAYS:
                    continue
                key = f"{verb_key}-{plan.id}-{pp.crop}-{'-'.join(pp.cells).lower()}"
                if garden.last_did(key):
                    continue
                out.append(Task(key=key, title=title, why=why, minutes=minutes, priority=2, kind="plan", due=due))
    return out


def weather_tasks(garden: Garden, forecast: Forecast, today: dt.date) -> list[Task]:
    out = []
    next3 = forecast.window(today, 3)
    next7 = forecast.window(today, 7)
    pots = [p.id for p in garden.plants if p.active and (a := garden.area(p.area)) and a.kind == "pots"]

    rain = sum(d.rain_in for d in next3)
    if rain >= 0.4:
        out.append(Task("rain-skip-watering", "Pause the drip timer for the rain", f"About {rain:.1f} in of rain in the next 3 days. Overwatered pots in cool weather is a classic cause of yellow leaves.", 5, 2, "weather", today))
    cold = [d for d in next7 if d.low <= 36]
    if cold:
        d = min(cold, key=lambda d: d.low)
        out.append(Task("frost-protect", "Cover tender plants for a cold night", f"Low of {d.low:.0f}°F on {d.date:%a %b %d}. Peppers, plumeria and young citrus mind frost.", 15, 1, "weather", d.date))
    hot = [d for d in next7 if d.high >= 90]
    if hot:
        d = hot[0]
        out.append(Task("heat-water", "Deep-water the pots before the heat", f"{d.high:.0f}°F on {d.date:%a %b %d}. Containers dry out fast; water the evening before.", 10, 1, "weather", d.date - dt.timedelta(days=1), pots))
    windy = [d for d in next3 if d.gust_mph >= 35]
    if windy:
        d = windy[0]
        out.append(Task("wind-secure", "Secure stakes, cages and the umbrella", f"Gusts to {d.gust_mph:.0f} mph on {d.date:%a %b %d}.", 10, 1, "weather", d.date))
    return out


def todo_tasks(garden: Garden, today: dt.date) -> list[Task]:
    out = []
    for t in garden.todos:
        if garden.last_did(t.key):
            continue
        if t.not_before and t.not_before > today:
            continue
        out.append(Task(t.key, t.title, t.why, t.minutes, t.priority, "todo", t.due or today, list(t.plants)))
    return out


def routine_tasks(garden: Garden, today: dt.date) -> list[Task]:
    out = []
    for r in garden.routines:
        if today.month not in r.months:
            continue
        last = garden.last_did(r.key)
        due = last + dt.timedelta(days=r.every_days) if last else today
        if (due - today).days > LOOKAHEAD_DAYS:
            continue
        last_text = f"Last done {last:%b} {last.day}." if last else "No record of this yet."
        out.append(Task(r.key, r.title, f"{r.why} {last_text}".strip(), r.minutes, r.priority, "routine", due))
    return out


def walkaround_task(garden: Garden, today: dt.date) -> list[Task]:
    stale = [p for p in garden.plants if p.active and (p.last_seen is None or (today - p.last_seen).days >= STALE_AFTER_DAYS)]
    if not stale:
        return []
    names = ", ".join(p.name for p in stale[:6]) + (" and more" if len(stale) > 6 else "")
    return [
        Task(
            "walkaround",
            "Walk around and snap a few photos",
            f"Not looked at in {STALE_AFTER_DAYS}+ days: {names}. A photo and one line per plant keeps the status page honest.",
            10,
            3,
            "check",
            today,
            [p.id for p in stale],
        )
    ]


def all_tasks(garden: Garden, forecast: Forecast) -> list[Task]:
    today = garden.today()
    tasks = (
        issue_tasks(garden, today)
        + weather_tasks(garden, forecast, today)
        + care_tasks(garden, today)
        + chore_tasks(garden, today)
        + plan_tasks(garden, today)
        + todo_tasks(garden, today)
        + routine_tasks(garden, today)
        + walkaround_task(garden, today)
    )
    return sorted(tasks, key=lambda t: t.sort_key(today))


# --------------------------------------------------------------------------- time budgets


@dataclass
class Session:
    name: str
    minutes: int
    blurb: str
    tasks: list[Task]

    @property
    def used(self) -> int:
        return sum(t.minutes for t in self.tasks)


def plan_session(tasks: list[Task], minutes: int, today: dt.date, horizon_days: int) -> list[Task]:
    """Fill a time budget, most urgent first, only with tasks due within the horizon."""
    chosen, used = [], 0
    for t in tasks:
        # an urgent seasonal chore is "due" for its whole window
        due = today if (t.kind == "season" and t.priority == 1) else t.due
        if due and (due - today).days > horizon_days:
            continue
        if used + t.minutes <= minutes:
            chosen.append(t)
            used += t.minutes
    return chosen


def sessions(garden: Garden, tasks: list[Task]) -> list[Session]:
    today = garden.today()
    budget = garden.time_budget
    weekly = int(budget.get("weekly_minutes", 30))
    big = int(budget.get("big_session_minutes", 240))
    return [
        Session("Quick check-in", 15, "Five minutes of looking, ten of doing.", plan_session(tasks, 15, today, 3)),
        Session("Your usual half hour", weekly, "The things that matter this week.", plan_session(tasks, weekly, today, 7)),
        Session("A big morning", big, f"Batch up everything coming in the next {LOOKAHEAD_DAYS} days.", plan_session(tasks, big, today, LOOKAHEAD_DAYS)),
    ]
