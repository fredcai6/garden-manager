"""The demo garden is the fixture: it must load clean, plan sensibly and build."""

import datetime as dt
from pathlib import Path

from garden_planner import tasks, weather
from garden_planner.cli import main
from garden_planner.model import load_garden
from garden_planner.site import build

DEMO = Path(__file__).parent.parent / "examples" / "demo-garden"


def demo():
    return load_garden(DEMO)


def test_demo_loads_without_problems():
    g = demo()
    assert g.problems == []
    assert g.today() == dt.date(2027, 5, 15)
    assert {p.id for p in g.plants} >= {"sungold", "shishito", "meyer-lemon"}


def test_check_command_passes():
    assert main(["check", str(DEMO)]) == 0


def test_tasks_from_every_source():
    g = demo()
    g.log = []  # the demo's garden log marks the May chores done; clear it to see them
    fc = weather.load(g, allow_fetch=False)
    ts = tasks.all_tasks(g, fc)
    kinds = {t.kind for t in ts}
    assert kinds >= {"check", "care", "season", "plan", "weather"}
    keys = {t.key for t in ts}
    assert "check-early-girl-spots" in keys
    assert "heat-water" in keys  # 91F in the saved forecast
    assert "buy-2027-summer-tomato-d4" in keys


def test_same_job_on_several_plants_is_one_task():
    g = demo()
    ts = tasks.all_tasks(g, weather.load(g, allow_fetch=False))
    tie = [t for t in ts if t.key == "tomato-tie"]
    assert len(tie) == 1 and len(tie[0].plant_ids) == 3


def test_logged_work_drops_off(tmp_path):
    g = demo()
    lemon = g.plant("meyer-lemon")
    from garden_planner.model import LogEntry

    lemon.log.append(LogEntry(date=g.today(), note="fed", did=["citrus-feed"]))
    ts = tasks.all_tasks(g, weather.load(g, allow_fetch=False))
    assert not any(t.key == "citrus-feed" for t in ts)


def test_sessions_fit_their_budgets():
    g = demo()
    ts = tasks.all_tasks(g, weather.load(g, allow_fetch=False))
    for s in tasks.sessions(g, ts):
        assert s.used <= s.minutes
        assert s.tasks, s.name


def test_chore_windows_wrap_the_year():
    assert tasks._window_start([11, 12, 1], dt.date(2027, 1, 10)) == dt.date(2026, 11, 1)
    assert tasks._window_end([11, 12, 1], dt.date(2026, 12, 13)) == dt.date(2027, 1, 31)


def test_build_writes_every_page(tmp_path):
    out = build(demo(), tmp_path / "site", allow_fetch=False)
    for page in ["index.html", "today.html", "season.html", "log.html", "plants/sungold.html", "static/style.css"]:
        assert (out / page).exists(), page
    html = (out / "index.html").read_text()
    assert "Sunny Corner Demo Garden" in html and "Shishito" in html


def test_fresh_issue_is_due_now(tmp_path):
    g = demo()
    shishito = g.plant("shishito")
    issue = shishito.issues[0]
    issue.next_check = g.today() + dt.timedelta(days=10)
    ts = tasks.issue_tasks(g, g.today())
    t = next(t for t in ts if t.key == "check-shishito-aphids")
    assert t.due == g.today() and t.title.startswith("Start on")


def test_garden_log_todos_and_routines():
    g = demo()
    ts = tasks.all_tasks(g, weather.load(g, allow_fetch=False))
    keys = {t.key for t in ts}
    assert "tomato-cages" in keys  # open todo
    assert "repot-lemon" not in keys  # hidden until June 15
    assert "drip-summer" not in keys  # done in log.yaml
    assert "mulch-refresh" not in keys
    weeding = [t for t in ts if t.key == "weeding"]
    assert weeding and weeding[0].due == dt.date(2027, 5, 23)  # 21 days after May 2


def test_faces_render_for_every_crop_and_status():
    from garden_planner import faces
    from garden_planner.model import STATUSES

    g = demo()
    for crop in g.crops.values():
        for status in STATUSES:
            svg = str(faces.icon(crop, status, 40))
            assert svg.startswith("<svg") and "|" not in svg
