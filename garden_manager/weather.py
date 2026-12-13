"""Weather: a 16-day daily forecast from Open-Meteo (free, no key), cached in the garden folder.

The cache is weather/forecast.json. `garden weather` refreshes it; `garden build`
refreshes it when it is older than MAX_AGE and falls back to the cache if the
network is down. A garden with `weather_source: file` (the demo) never fetches.
"""

from __future__ import annotations

import datetime as dt
import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .model import Garden

API = "https://api.open-meteo.com/v1/forecast"
MAX_AGE = dt.timedelta(hours=6)
DAILY_FIELDS = [
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "precipitation_probability_max",
    "wind_gusts_10m_max",
]

# WMO weather codes -> (emoji, label)
CODES: dict[int, tuple[str, str]] = {
    0: ("☀️", "Clear"),
    1: ("🌤️", "Mostly clear"),
    2: ("⛅", "Partly cloudy"),
    3: ("☁️", "Overcast"),
    45: ("🌫️", "Fog"),
    48: ("🌫️", "Fog"),
    51: ("🌦️", "Light drizzle"),
    53: ("🌦️", "Drizzle"),
    55: ("🌧️", "Heavy drizzle"),
    61: ("🌦️", "Light rain"),
    63: ("🌧️", "Rain"),
    65: ("🌧️", "Heavy rain"),
    80: ("🌦️", "Showers"),
    81: ("🌧️", "Showers"),
    82: ("⛈️", "Heavy showers"),
    95: ("⛈️", "Thunderstorm"),
    96: ("⛈️", "Thunderstorm"),
    99: ("⛈️", "Thunderstorm"),
}


@dataclass
class Day:
    date: dt.date
    code: int
    high: float
    low: float
    rain_in: float
    rain_chance: int
    gust_mph: float

    @property
    def emoji(self) -> str:
        return CODES.get(self.code, ("🌡️", ""))[0]

    @property
    def label(self) -> str:
        return CODES.get(self.code, ("", f"code {self.code}"))[1]


@dataclass
class Forecast:
    days: list[Day]
    fetched_at: dt.datetime | None
    stale: bool = False
    error: str = ""

    def window(self, start: dt.date, n: int) -> list[Day]:
        return [d for d in self.days if start <= d.date < start + dt.timedelta(days=n)]


def cache_path(garden: Garden) -> Path:
    return garden.root / "weather" / "forecast.json"


def fetch(lat: float, lon: float, timezone: str) -> dict:
    query = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "daily": ",".join(DAILY_FIELDS),
            "temperature_unit": "fahrenheit",
            "precipitation_unit": "inch",
            "wind_speed_unit": "mph",
            "timezone": timezone,
            "forecast_days": 16,
        }
    )
    req = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": "garden-manager"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.load(resp)
    data["fetched_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return data


def refresh(garden: Garden) -> Path:
    loc = garden.location
    data = fetch(loc["lat"], loc["lon"], loc.get("timezone", "auto"))
    path = cache_path(garden)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n")
    return path


def parse(data: dict) -> list[Day]:
    d = data["daily"]
    days = []
    for i, date in enumerate(d["time"]):
        def val(key: str, default: float = 0.0) -> float:
            v = d.get(key, [None] * (i + 1))[i]
            return default if v is None else v

        days.append(
            Day(
                date=dt.date.fromisoformat(date),
                code=int(val("weather_code")),
                high=round(val("temperature_2m_max")),
                low=round(val("temperature_2m_min")),
                rain_in=round(val("precipitation_sum"), 2),
                rain_chance=int(val("precipitation_probability_max")),
                gust_mph=round(val("wind_gusts_10m_max")),
            )
        )
    return days


def load(garden: Garden, allow_fetch: bool = True) -> Forecast:
    path = cache_path(garden)
    error = ""
    data = json.loads(path.read_text()) if path.exists() else None
    fetched = dt.datetime.fromisoformat(data["fetched_at"]) if data and data.get("fetched_at") else None
    too_old = fetched is None or dt.datetime.now(dt.timezone.utc) - fetched > MAX_AGE
    if allow_fetch and garden.weather_source == "open-meteo" and too_old:
        try:
            refresh(garden)
            data = json.loads(path.read_text())
            fetched = dt.datetime.fromisoformat(data["fetched_at"])
        except (OSError, ValueError, KeyError) as exc:
            error = f"could not refresh the forecast ({exc}); showing the last saved one"
    if data is None:
        return Forecast(days=[], fetched_at=None, stale=True, error=error or "no forecast saved yet")
    stale = garden.weather_source == "open-meteo" and (
        fetched is None or dt.datetime.now(dt.timezone.utc) - fetched > dt.timedelta(days=1)
    )
    return Forecast(days=parse(data), fetched_at=fetched, stale=stale, error=error)
