"""WeatherAPI.com, used only when WEATHERAPI_KEY is set. One request per spot."""

import asyncio

import httpx

from ..schema import Reading, Series, Spot
from .base import num

URL = "https://api.weatherapi.com/v1/forecast.json"

# WeatherAPI condition code -> nearest WMO code
CODES = {
    1000: 0,
    1003: 2,
    1006: 3,
    1009: 3,
    1030: 45,
    1135: 45,
    1147: 48,
    1063: 80,
    1150: 51,
    1153: 51,
    1168: 56,
    1171: 57,
    1180: 61,
    1183: 61,
    1186: 63,
    1189: 63,
    1192: 65,
    1195: 65,
    1198: 66,
    1201: 67,
    1240: 80,
    1243: 81,
    1246: 82,
    1066: 85,
    1069: 66,
    1072: 56,
    1114: 73,
    1117: 75,
    1204: 66,
    1207: 67,
    1210: 71,
    1213: 71,
    1216: 73,
    1219: 73,
    1222: 75,
    1225: 75,
    1237: 77,
    1249: 66,
    1252: 67,
    1255: 85,
    1258: 86,
    1261: 77,
    1264: 77,
    1087: 95,
    1273: 95,
    1276: 95,
    1279: 95,
    1282: 95,
}


def _reading(row: dict, t: int) -> Reading:
    code = (row.get("condition") or {}).get("code")
    vis = num(row.get("vis_km"))
    return Reading(
        valid_at=t,
        temperature_2m=num(row.get("temp_c")),
        precipitation=num(row.get("precip_mm")),
        precipitation_probability=num(row.get("chance_of_rain")),
        pressure_msl=num(row.get("pressure_mb")),
        wind_speed_10m=num(row.get("wind_kph")),
        wind_gusts_10m=num(row.get("gust_kph")),
        weather_code=CODES.get(code),
        visibility=vis * 1000 if vis is not None else None,
        cloud_cover=num(row.get("cloud")),
        relative_humidity_2m=num(row.get("humidity")),
        apparent_temperature=num(row.get("feelslike_c")),
        uv_index=num(row.get("uv")),
        wind_direction_10m=num(row.get("wind_degree")),
        is_day=row.get("is_day"),
    )


def parse(payload: dict, spot: Spot, now: int) -> Series:
    hours = [h for day in payload["forecast"]["forecastday"] for h in day["hour"]]
    hourly = [
        _reading(h, int(h["time_epoch"]))
        for h in hours
        if now - 3 * 3600 <= int(h["time_epoch"]) <= now + 30 * 3600
    ]
    cur = payload.get("current")
    return Series(
        key="weatherapi:forecast",
        provider="weatherapi",
        model="forecast",
        label="WeatherAPI",
        spot_id=spot.id,
        fetched_at=now,
        hourly=hourly,
        current=_reading(cur, int(cur.get("last_updated_epoch", now))) if cur else None,
    )


class WeatherApi:
    name = "weatherapi"

    def __init__(self, key: str):
        self.key = key

    async def _one(self, client: httpx.AsyncClient, spot: Spot, now: int) -> Series:
        params = {
            "key": self.key,
            "q": f"{spot.latitude:.4f},{spot.longitude:.4f}",
            "days": 2,
            "aqi": "no",
            "alerts": "no",
        }
        r = await client.get(URL, params=params)
        r.raise_for_status()
        return parse(r.json(), spot, now)

    async def fetch(self, client: httpx.AsyncClient, spots: list[Spot], now: int) -> list[Series]:
        results = await asyncio.gather(
            *(self._one(client, s, now) for s in spots), return_exceptions=True
        )
        ok = [r for r in results if isinstance(r, Series)]
        if spots and not ok:
            raise next(r for r in results if isinstance(r, BaseException))
        return ok
