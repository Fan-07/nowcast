"""Open-Meteo, keyless. One request covers every spot and every configured model."""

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
HOURLY = [
    "temperature_2m",
    "precipitation",
    "precipitation_probability",
    "rain",
    "showers",
    "surface_pressure",
    "pressure_msl",
    "wind_speed_10m",
    "wind_gusts_10m",
    "cape",
    "weather_code",
    "visibility",
    "cloud_cover",
    "relative_humidity_2m",
    "apparent_temperature",
    "uv_index",
    "wind_direction_10m",
    "is_day",
]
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


def parse(payload: dict | list, spots: list[Spot], models: list[str], now: int) -> list[Series]:
    places = payload if isinstance(payload, list) else [payload]
    single = len(models) == 1
    out = []
    for spot, place in zip(spots, places):
        for model in models:
            hourly = _rows(place.get("hourly"), HOURLY, model, single)
            if not hourly:
                continue
            minutely = _rows(place.get("minutely_15"), MINUTELY, model, single)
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
        params = {
            "latitude": ",".join(f"{s.latitude:.4f}" for s in spots),
            "longitude": ",".join(f"{s.longitude:.4f}" for s in spots),
            "hourly": ",".join(HOURLY),
            "minutely_15": ",".join(MINUTELY),
            "models": ",".join(self.models),
            "timeformat": "unixtime",
            "timezone": "GMT",
            "past_hours": 3,
            "forecast_hours": 56,  # two days past the 4 h window, for the daily pressure rhythm
            "past_minutely_15": 4,
            "forecast_minutely_15": 24,
        }
        r = await client.get(URL, params=params)
        if r.status_code == 429:
            self.resting_until = now + self.REST_SECONDS
        r.raise_for_status()
        return parse(r.json(), spots, self.models, now)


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
