"""OpenWeatherMap free API, used only when OPENWEATHERMAP_KEY is set. Its forecast is 3-hourly."""

import asyncio

import httpx

from ..schema import Reading, Series, Spot
from .base import num

CURRENT_URL = "https://api.openweathermap.org/data/2.5/weather"
FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"
STEP_HOURS = 3


def wmo(owm_id: int | None) -> int | None:
    """OpenWeatherMap condition id -> nearest WMO code."""
    if owm_id is None:
        return None
    exact = {
        500: 61,
        501: 63,
        502: 65,
        503: 65,
        504: 65,
        511: 66,
        520: 80,
        521: 81,
        522: 82,
        531: 82,
        600: 71,
        601: 73,
        602: 75,
        620: 85,
        621: 86,
        622: 86,
        800: 0,
        801: 1,
        802: 2,
        803: 3,
        804: 3,
    }
    if owm_id in exact:
        return exact[owm_id]
    return {2: 95, 3: 53, 5: 63, 6: 73, 7: 45}.get(owm_id // 100)


def _reading(row: dict, t: int, rain_key: str, hours: int) -> Reading:
    main, wind = row.get("main") or {}, row.get("wind") or {}
    rain = num((row.get("rain") or {}).get(rain_key))
    snow = num((row.get("snow") or {}).get(rain_key))
    total = None if rain is None and snow is None else ((rain or 0) + (snow or 0)) / hours
    speed, gust = num(wind.get("speed")), num(wind.get("gust"))
    pop = num(row.get("pop"))
    return Reading(
        valid_at=t,
        temperature_2m=num(main.get("temp")),
        precipitation=round(total, 2) if total is not None else 0.0,
        rain=round(rain / hours, 2) if rain is not None else None,
        precipitation_probability=round(pop * 100) if pop is not None else None,
        surface_pressure=num(main.get("grnd_level")),
        pressure_msl=num(main.get("sea_level") or main.get("pressure")),
        wind_speed_10m=round(speed * 3.6, 1) if speed is not None else None,
        wind_gusts_10m=round(gust * 3.6, 1) if gust is not None else None,
        weather_code=wmo(((row.get("weather") or [{}])[0]).get("id")),
        visibility=num(row.get("visibility")),
        cloud_cover=num((row.get("clouds") or {}).get("all")),
        relative_humidity_2m=num(main.get("humidity")),
        apparent_temperature=num(main.get("feels_like")),
        wind_direction_10m=num(wind.get("deg")),
    )


def parse(current: dict, forecast: dict, spot: Spot, now: int) -> Series:
    hourly = [
        _reading(row, int(row["dt"]), "3h", STEP_HOURS)
        for row in forecast.get("list", [])
        if int(row["dt"]) <= now + 30 * 3600
    ]
    return Series(
        key="openweathermap:forecast",
        provider="openweathermap",
        model="forecast",
        label="OpenWeatherMap",
        spot_id=spot.id,
        fetched_at=now,
        step_minutes=STEP_HOURS * 60,
        current=_reading(current, int(current.get("dt", now)), "1h", 1) if current else None,
        hourly=hourly,
    )


class OpenWeatherMap:
    name = "openweathermap"

    def __init__(self, key: str):
        self.key = key

    async def _one(self, client: httpx.AsyncClient, spot: Spot, now: int) -> Series:
        params = {
            "lat": f"{spot.latitude:.4f}",
            "lon": f"{spot.longitude:.4f}",
            "appid": self.key,
            "units": "metric",
        }
        cur, fc = await asyncio.gather(
            client.get(CURRENT_URL, params=params),
            client.get(FORECAST_URL, params={**params, "cnt": 12}),
        )
        cur.raise_for_status()
        fc.raise_for_status()
        return parse(cur.json(), fc.json(), spot, now)

    async def fetch(self, client: httpx.AsyncClient, spots: list[Spot], now: int) -> list[Series]:
        results = await asyncio.gather(
            *(self._one(client, s, now) for s in spots), return_exceptions=True
        )
        ok = [r for r in results if isinstance(r, Series)]
        if spots and not ok:
            raise next(r for r in results if isinstance(r, BaseException))
        return ok
