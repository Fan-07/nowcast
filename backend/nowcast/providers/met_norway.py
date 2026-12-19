"""MET Norway (api.met.no), keyless and worldwide. One request per spot.

Their terms ask for a User-Agent that names the app, at most 4 decimals in coordinates, and no
more than about 20 requests a second. Hourly steps cover the first two to three days, then the
steps are six hours apart.
"""

import asyncio
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from ..schema import Reading, Series, Spot
from .base import current_from, get_json, num

URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
HEADERS = {"User-Agent": "nowcast/0.1 (local weather nowcast)"}
HOUR = 3600
KMH_PER_MS = 3.6
AT_ONCE = 8  # their limit is about 20 a second; a long road asks for many points together
_gates: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}  # a semaphore serves one loop

# MET Norway symbol (without _day/_night/_polartwilight) -> nearest WMO code
CODES = {
    "clearsky": 0,
    "fair": 1,
    "partlycloudy": 2,
    "cloudy": 3,
    "fog": 45,
    "lightrainshowers": 80,
    "rainshowers": 81,
    "heavyrainshowers": 82,
    "lightrain": 61,
    "rain": 63,
    "heavyrain": 65,
    "lightsleetshowers": 80,
    "sleetshowers": 81,
    "heavysleetshowers": 82,
    "lightsleet": 66,
    "sleet": 67,
    "heavysleet": 67,
    "lightsnowshowers": 85,
    "snowshowers": 85,
    "heavysnowshowers": 86,
    "lightsnow": 71,
    "snow": 73,
    "heavysnow": 75,
}


def code_for(symbol: str | None) -> int | None:
    if not symbol:
        return None
    base = symbol.split("_")[0]
    if "thunder" in base:
        return 95
    return CODES.get(base)


def _is_day(symbol: str | None) -> float | None:
    if not symbol or "_" not in symbol:
        return None
    return 0.0 if symbol.endswith("_night") else 1.0


def _epoch(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


def _speed(value) -> float | None:
    v = num(value)
    return None if v is None else round(v * KMH_PER_MS, 1)


def _steps(payload: dict) -> list[tuple[int, dict]]:
    rows = ((payload.get("properties") or {}).get("timeseries")) or []
    return [(_epoch(r["time"]), r.get("data") or {}) for r in rows if r.get("time")]


def parse(payload: dict, spot: Spot, now: int) -> Series:
    """Hourly rows from now - 3 h to now + 56 h. Rain and the weather code describe the hour
    ending at each row, like the other sources, so each comes from the step an hour earlier."""
    steps = [(t, d) for t, d in _steps(payload) if "next_1_hours" in d]
    ahead = {t + HOUR: d["next_1_hours"] for t, d in steps}
    hourly = []
    for t, data in steps:
        if not now - 3 * HOUR <= t <= now + 56 * HOUR:
            continue
        inst = (data.get("instant") or {}).get("details") or {}
        own = data["next_1_hours"].get("summary", {}).get("symbol_code")
        past = ahead.get(t) or {}
        past_details = past.get("details") or {}
        hourly.append(
            Reading(
                valid_at=t,
                temperature_2m=num(inst.get("air_temperature")),
                precipitation=num(past_details.get("precipitation_amount")),
                precipitation_probability=num(past_details.get("probability_of_precipitation")),
                pressure_msl=num(inst.get("air_pressure_at_sea_level")),
                wind_speed_10m=_speed(inst.get("wind_speed")),
                wind_gusts_10m=_speed(inst.get("wind_speed_of_gust")),
                weather_code=code_for((past.get("summary") or {}).get("symbol_code") or own),
                cloud_cover=num(inst.get("cloud_area_fraction")),
                relative_humidity_2m=num(inst.get("relative_humidity")),
                apparent_temperature=num(inst.get("apparent_air_temperature")),
                uv_index=num(inst.get("ultraviolet_index_clear_sky")),
                wind_direction_10m=num(inst.get("wind_from_direction")),
                is_day=_is_day(own),
            )
        )
    return Series(
        key="met_norway:forecast",
        provider="met_norway",
        model="forecast",
        label="MET Norway",
        spot_id=spot.id,
        fetched_at=now,
        hourly=hourly,
        current=current_from(hourly, now),
    )


async def _get(client: httpx.AsyncClient, lat: float, lon: float) -> dict:
    loop = asyncio.get_running_loop()
    if loop not in _gates:
        for old in [k for k in _gates if k.is_closed()]:
            del _gates[old]
        _gates[loop] = asyncio.Semaphore(AT_ONCE)
    params = {"lat": f"{lat:.4f}", "lon": f"{lon:.4f}"}
    async with _gates[loop]:
        return await get_json(client, URL, params, headers=HEADERS)


class MetNorway:
    name = "met_norway"

    async def fetch(self, client: httpx.AsyncClient, spots: list[Spot], now: int) -> list[Series]:
        results = await asyncio.gather(
            *(_get(client, s.latitude, s.longitude) for s in spots), return_exceptions=True
        )
        ok = [parse(r, s, now) for s, r in zip(spots, results) if isinstance(r, dict)]
        if spots and not ok:
            raise next(r for r in results if isinstance(r, BaseException))
        return ok


def days(payload: dict, timezone: str, now: int) -> list[dict]:
    """Daily rows shaped like Open-Meteo's (see open_meteo.fetch_days), from today on.
    MET Norway gives no daily chance of rain, so `chance` is None."""
    zone = ZoneInfo(timezone)
    today = datetime.fromtimestamp(now, zone).date()
    by_day: dict = defaultdict(lambda: {"temps": [], "rain": 0.0, "codes": [], "cloud": []})
    for t, data in _steps(payload):
        date = datetime.fromtimestamp(t, zone).date()
        if date < today:
            continue
        day = by_day[date]
        inst = (data.get("instant") or {}).get("details") or {}
        if (temp := num(inst.get("air_temperature"))) is not None:
            day["temps"].append(temp)
        if (cloud := num(inst.get("cloud_area_fraction"))) is not None:
            day["cloud"].append(cloud)
        block = data.get("next_1_hours") or data.get("next_6_hours") or {}
        details = block.get("details") or {}
        day["rain"] += num(details.get("precipitation_amount")) or 0.0
        for extreme in ("air_temperature_max", "air_temperature_min"):
            if (v := num(details.get(extreme))) is not None:
                day["temps"].append(v)
        if (code := code_for((block.get("summary") or {}).get("symbol_code"))) is not None:
            day["codes"].append(code)
    rows = []
    for date in sorted(by_day)[:10]:
        day = by_day[date]
        if not day["temps"]:
            continue
        midnight = datetime(date.year, date.month, date.day, tzinfo=zone)
        rows.append(
            {
                "at": int(midnight.timestamp()),
                "high": max(day["temps"]),
                "low": min(day["temps"]),
                "chance": None,
                "rain": round(day["rain"], 1),
                "code": max(day["codes"]) if day["codes"] else None,
                "cloud": sum(day["cloud"]) / len(day["cloud"]) if day["cloud"] else None,
            }
        )
    return rows


async def fetch_days(
    client: httpx.AsyncClient, lat: float, lon: float, timezone: str, now: int
) -> list[dict]:
    return days(await _get(client, lat, lon), timezone, now)
