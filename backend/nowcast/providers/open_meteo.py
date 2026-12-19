"""Open-Meteo, keyless. Two requests cover every spot: what the engine compares, from every
configured model, and the finer details for the page, from Open-Meteo's own best blend.

The free plan allows 10,000 calls a day, and a request costs about one call per ten variables per
model per spot. Asking each model only for what the models are compared on, and the details only
once, halves the cost, which doubles how many places the server can keep up to date.
"""

import asyncio
import logging

import httpx

from ..schema import Reading, Series, Spot
from .base import SourceError, current_from, get_json, num

URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
DAILY = {
    "high": "temperature_2m_max",
    "low": "temperature_2m_min",
    "chance": "precipitation_probability_max",
    "rain": "precipitation_sum",
    "code": "weather_code",
    "cloud": "cloud_cover_mean",
}
log = logging.getLogger(__name__)

# What the engine reads from every model: rain, wind, storms, pressure, temperature and sky.
CORE = [
    "temperature_2m",
    "precipitation",
    "precipitation_probability",
    "showers",
    "surface_pressure",
    "wind_gusts_10m",
    "cape",
    "weather_code",
    "cloud_cover",
]
# Only shown on the page, so asked once (best blend) and added to the first model's hours.
DETAIL = [
    "pressure_msl",
    "wind_speed_10m",
    "visibility",
    "relative_humidity_2m",
    "apparent_temperature",
    "uv_index",
    "wind_direction_10m",
    "is_day",
]
HOURLY = CORE + DETAIL
# Open-Meteo has no pressure or probability at 15-minute resolution.
MINUTELY = [
    "temperature_2m",
    "precipitation",
    "rain",
    "wind_speed_10m",
    "wind_gusts_10m",
    "cape",
    "weather_code",
    "visibility",
]
LABELS = {
    "ecmwf": "ECMWF",
    "gfs": "GFS",
    "icon": "ICON",
    "gem": "GEM",
    "jma": "JMA",
    "meteofrance": "Météo-France",
    "ukmo": "UKMO",
    "knmi": "KNMI",
    "dmi": "DMI",
}


def label_for(model: str) -> str:
    return next((v for k, v in LABELS.items() if model.startswith(k)), model)


def _rows(block: dict | None, fields: list[str], model: str, single: bool) -> list[Reading]:
    if not block or "time" not in block:
        return []
    columns = {f: block.get(f"{f}_{model}", block.get(f) if single else None) for f in fields}
    out = []
    for i, t in enumerate(block["time"]):
        values = {f: num(col[i]) if col and i < len(col) else None for f, col in columns.items()}
        if all(v is None for v in values.values()):
            continue  # a model that does not cover this time
        if values.get("weather_code") is not None:
            values["weather_code"] = int(values["weather_code"])
        out.append(Reading(valid_at=int(t), **values))
    return out


def _places(payload: dict | list | None) -> list[dict]:
    return payload if isinstance(payload, list) else [payload] if payload else []


def _fill(rows: list[Reading], extra: list[Reading]) -> list[Reading]:
    """The rows with the gaps filled from `extra` at the same times."""
    by_time = {r.valid_at: r for r in extra}
    out = []
    for r in rows:
        if (more := by_time.get(r.valid_at)) is None:
            out.append(r)
            continue
        found = more.model_dump(exclude_none=True, exclude={"valid_at"})
        out.append(r.model_copy(update={k: v for k, v in found.items() if getattr(r, k) is None}))
    return out


def parse(
    payload: dict | list,
    spots: list[Spot],
    models: list[str],
    now: int,
    detail: dict | list | None = None,
) -> list[Series]:
    """One series per model and spot. `detail` (the best-blend answer) adds the page-only fields
    and the 15-minute steps to the first model that has data."""
    places, extras = _places(payload), _places(detail)
    single = len(models) == 1
    out = []
    for i, (spot, place) in enumerate(zip(spots, places)):
        extra = extras[i] if i < len(extras) else {}
        first = True
        for model in models:
            hourly = _rows(place.get("hourly"), HOURLY, model, single)
            if not hourly:
                continue
            minutely = _rows(place.get("minutely_15"), MINUTELY, model, single)
            if first and extra:
                hourly = _fill(hourly, _rows(extra.get("hourly"), DETAIL, model, True))
                minutely = minutely or _rows(extra.get("minutely_15"), MINUTELY, model, True)
            first = False
            out.append(
                Series(
                    key=f"open_meteo:{model}",
                    provider="open_meteo",
                    model=model,
                    label=label_for(model),
                    spot_id=spot.id,
                    fetched_at=now,
                    current=current_from(minutely, now) or current_from(hourly, now),
                    minutely_15=minutely,
                    hourly=hourly,
                )
            )
    return out


class OpenMeteo:
    name = "open_meteo"

    # After "too many requests" (Open-Meteo's free daily limit), wait this long before asking
    # again, so polling does not keep spending a quota that is already used up.
    REST_SECONDS = 3600

    def __init__(self, models: list[str]):
        self.models = models
        self.resting_until = 0

    async def fetch(self, client: httpx.AsyncClient, spots: list[Spot], now: int) -> list[Series]:
        if not spots:
            return []
        if now < self.resting_until:
            raise SourceError("over its request limit; resting")
        where = {
            "latitude": ",".join(f"{s.latitude:.4f}" for s in spots),
            "longitude": ",".join(f"{s.longitude:.4f}" for s in spots),
            "timeformat": "unixtime",
            "timezone": "GMT",
            "past_hours": 3,
            "forecast_hours": 56,  # two days past the 4 h window, for the daily pressure rhythm
        }
        compared = where | {"hourly": ",".join(CORE), "models": ",".join(self.models)}
        details = where | {
            "hourly": ",".join(DETAIL),
            "minutely_15": ",".join(MINUTELY),
            "past_minutely_15": 4,
            "forecast_minutely_15": 24,
        }
        main, more = await asyncio.gather(
            self._get(client, compared, now),
            self._get(client, details, now),
            return_exceptions=True,
        )
        if isinstance(main, BaseException):
            raise main
        if isinstance(more, BaseException):
            log.info("open_meteo details missing this time: %s", more)  # the page shows less
            more = None
        return parse(main, spots, self.models, now, more)

    async def _get(self, client: httpx.AsyncClient, params: dict, now: int):
        r = await client.get(URL, params=params)
        if r.status_code == 429:
            self.resting_until = now + self.REST_SECONDS
        r.raise_for_status()
        return r.json()


async def lookup_timezone(client: httpx.AsyncClient, lat: float, lon: float) -> str:
    params = {"latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 1}
    body = await get_json(client, URL, params)
    return body.get("timezone") or "UTC"


async def fetch_days(client: httpx.AsyncClient, lat: float, lon: float) -> tuple[str, list[dict]]:
    """The place's timezone, and ten days starting with today there."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": ",".join(DAILY.values()),
        "forecast_days": 10,
        "timezone": "auto",
        "timeformat": "unixtime",
    }
    body = await get_json(client, URL, params)
    daily = body.get("daily") or {}
    rows = [
        {"at": t}
        | {
            name: next(iter((daily.get(field) or [])[i : i + 1]), None)
            for name, field in DAILY.items()
        }
        for i, t in enumerate(daily.get("time") or [])
    ]
    return body.get("timezone") or "UTC", [r for r in rows if r["high"] is not None]


async def fetch_air(client: httpx.AsyncClient, lat: float, lon: float) -> int | None:
    """US air quality index, or None where it is not known."""
    body = await get_json(client, AIR_URL, {"latitude": lat, "longitude": lon, "current": "us_aqi"})
    value = (body.get("current") or {}).get("us_aqi")
    return None if value is None else round(value)
