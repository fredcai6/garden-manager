"""Mistakes in garden files come back as readable problems, not crashes."""

from pathlib import Path

from garden_planner.model import load_garden

GARDEN = """
name: Test
region: socal-coastal
location: {name: here, lat: 0, lon: 0}
weather_source: file
areas:
  - {id: bed, name: Bed, kind: bed, grid: {cols: 2, rows: 2}}
"""


def make(tmp_path: Path, plant: str) -> list[str]:
    (tmp_path / "garden.yaml").write_text(GARDEN)
    (tmp_path / "plants").mkdir()
    (tmp_path / "plants" / "x.yaml").write_text(plant)
    return load_garden(tmp_path).problems


def test_clean_plant(tmp_path):
    assert make(tmp_path, "id: x\nname: X\ncrop: tomato\narea: bed\nstatus: ok\ncells: [A1]\n") == []


def test_bad_status_cell_area_crop_and_date(tmp_path):
    problems = make(
        tmp_path,
        "id: x\nname: X\ncrop: zucchinizilla\narea: patio\nstatus: grumpy\ncells: [Z9]\nlog:\n  - {date: 'last tuesday', note: hi}\n",
    )
    text = "\n".join(problems)
    for needle in ["grumpy", "patio", "zucchinizilla", "not a date"]:
        assert needle in text, needle


def test_cell_outside_grid(tmp_path):
    problems = make(tmp_path, "id: x\nname: X\ncrop: tomato\narea: bed\nstatus: ok\ncells: [C1]\n")
    assert any("outside" in p for p in problems)


def test_missing_photo(tmp_path):
    problems = make(
        tmp_path,
        "id: x\nname: X\ncrop: tomato\narea: bed\nstatus: ok\nlog:\n  - {date: 2026-01-01, note: hi, photos: [photos/nope.jpg]}\n",
    )
    assert any("nope.jpg" in p for p in problems)
