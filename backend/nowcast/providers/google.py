"""Google Maps Platform: weather, place search and routes. Used only when a key is set.

The key travels in a header, so it never ends up in a logged address.
"""

import asyncio
from datetime import UTC, datetime

import httpx

from ..engine.journey import Road, Step, Traffic
from ..errors import NoRoute
from ..schema import Reading, Series, Spot
from .base import SourceError, get_json

WEATHER = "https://weather.googleapis.com/v1"
PLACES = "https://places.googleapis.com/v1"
ROUTES = "https://routes.googleapis.com/directions/v2:computeRoutes"
TRAVEL_MODES = {"drive": "DRIVE", "bicycle": "BICYCLE", "walk": "WALK"}
SPEEDS = {"SLOW": "slow", "TRAFFIC_JAM": "jam"}
GEOCODE = "https://maps.googleapis.com/maps/api/geocode/json"
HOUR, QUARTER = 3600, 900
TILE_LEAD_SECONDS = 6 * HOUR

# Google condition -> nearest WMO code
WMO = {
    "CLEAR": 0,
    "MOSTLY_CLEAR": 1,
    "PARTLY_CLOUDY": 2,
    "MOSTLY_CLOUDY": 3,
    "CLOUDY": 3,
    "WINDY": 2,
    "WIND_AND_RAIN": 63,
    "LIGHT_RAIN_SHOWERS": 80,
    "CHANCE_OF_SHOWERS": 80,
    "SCATTERED_SHOWERS": 80,
    "RAIN_SHOWERS": 81,
    "HEAVY_RAIN_SHOWERS": 82,
    "LIGHT_TO_MODERATE_RAIN": 61,
    "MODERATE_TO_HEAVY_RAIN": 65,
    "RAIN": 63,
    "LIGHT_RAIN": 61,
    "HEAVY_RAIN": 65,
    "RAIN_PERIODICALLY_HEAVY": 65,
    "LIGHT_SNOW_SHOWERS": 85,
    "CHANCE_OF_SNOW_SHOWERS": 85,
    "SCATTERED_SNOW_SHOWERS": 85,
    "SNOW_SHOWERS": 85,
    "HEAVY_SNOW_SHOWERS": 86,
    "LIGHT_TO_MODERATE_SNOW": 71,
    "MODERATE_TO_HEAVY_SNOW": 75,
    "SNOW": 73,
    "LIGHT_SNOW": 71,
    "HEAVY_SNOW": 75,
    "SNOWSTORM": 75,
    "SNOW_PERIODICALLY_HEAVY": 75,
    "HEAVY_SNOW_STORM": 75,
    "BLOWING_SNOW": 73,
    "RAIN_AND_SNOW": 66,
    "HAIL": 96,
    "HAIL_SHOWERS": 96,
    "THUNDERSTORM": 95,
    "THUNDERSHOWER": 95,
    "LIGHT_THUNDERSTORM_RAIN": 95,
    "SCATTERED_THUNDERSTORMS": 95,
    "HEAVY_THUNDERSTORM": 99,
    "FOG": 45,
}


def _time(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


def _dig(row: dict, *keys):
    for k in keys:
        row = (row or {}).get(k)
    return row


def _moment(row: dict) -> dict:
    """What is true at an instant."""
    visibility = _dig(row, "visibility", "distance")
    day = row.get("isDaytime")
    return {
        "temperature_2m": _dig(row, "temperature", "degrees"),
        "apparent_temperature": _dig(row, "feelsLikeTemperature", "degrees"),
        "pressure_msl": _dig(row, "airPressure", "meanSeaLevelMillibars"),
        "wind_speed_10m": _dig(row, "wind", "speed", "value"),
        "wind_direction_10m": _dig(row, "wind", "direction", "degrees"),
        "relative_humidity_2m": row.get("relativeHumidity"),
        "cloud_cover": row.get("cloudCover"),
        "uv_index": row.get("uvIndex"),
        "visibility": None if visibility is None else visibility * 1000,
        "is_day": None if day is None else int(day),
    }


def _during(row: dict) -> dict:
    """What happens over a period."""
    return {
        "precipitation": _dig(row, "precipitation", "qpf", "quantity"),
        "precipitation_probability": _dig(row, "precipitation", "probability", "percent"),
        "wind_gusts_10m": _dig(row, "wind", "gust", "value"),
        "weather_code": WMO.get(_dig(row, "weatherCondition", "type")),
    }


def hourly(rows: list[dict]) -> list[Reading]:
    """Google describes the hour from startTime; ours end at their timestamp."""
    at: dict[int, dict] = {}
    for row in rows:
        at.setdefault(_time(row["interval"]["startTime"]), {}).update(_moment(row))
        at.setdefault(_time(row["interval"]["endTime"]), {}).update(_during(row))
    return [Reading(valid_at=t, **fields) for t, fields in sorted(at.items())]


def quarters(segments: list[dict]) -> list[Reading]:
    """The minute forecast, added up into 15-minute steps."""
    rain: dict[int, float] = {}
    chance: dict[int, int] = {}
    for s in segments:
        end = _time(s["timeFrame"]["endTime"])
        step = -(-end // QUARTER) * QUARTER
        amount = (_dig(s, "qpf", "quantity") or 0) + (_dig(s, "snowfallAmount", "quantity") or 0)
        rain[step] = rain.get(step, 0) + amount
        chance[step] = max(chance.get(step, 0), s.get("probability") or 0)
    return [
        Reading(valid_at=t, precipitation=round(rain[t], 2), precipitation_probability=chance[t])
        for t in sorted(rain)
    ]


class GoogleWeather:
    """Google's own forecast, as one more source. Used only when a key is set."""

    name = "google"

    def __init__(self, key: str):
        self.headers = {"X-Goog-Api-Key": key}
        self._slots = asyncio.Semaphore(12)

    async def _ask(self, client, path: str, spot: Spot, **extra):
        where = {"location.latitude": spot.latitude, "location.longitude": spot.longitude}
        async with self._slots:
            return await get_json(client, f"{WEATHER}/{path}", where | extra, headers=self.headers)

    async def _minutes(self, client, spot: Spot) -> list[Reading]:
        """Not offered everywhere; the hourly forecast stands without it."""
        try:
            body = await self._ask(client, "forecast/minutes:lookup", spot, pageSize=200)
            return quarters(body.get("segments") or [])
        except (SourceError, KeyError, TypeError):
            return []

    async def _one(self, client, spot: Spot, now: int) -> Series:
        current, hours, minutes = await asyncio.gather(
            self._ask(client, "currentConditions:lookup", spot),
            self._ask(client, "forecast/hours:lookup", spot, hours=36, pageSize=36),
            self._minutes(client, spot),
        )
        return Series(
            key="google:forecast",
            provider="google",
            model="forecast",
            label="Google",
            spot_id=spot.id,
            fetched_at=now,
            hourly=hourly(hours["forecastHours"]),
            minutely_15=minutes,
            current=Reading(
                valid_at=_time(current["currentTime"]), **_moment(current), **_during(current)
            ),
        )

    async def fetch(self, client, spots: list[Spot], now: int) -> list[Series]:
        results = await asyncio.gather(
            *(self._one(client, s, now) for s in spots), return_exceptions=True
        )
        ok = [r for r in results if isinstance(r, Series)]
        if spots and not ok:
            raise next(r for r in results if isinstance(r, BaseException))
        return ok


class GoogleMaps:
    """Place search, reverse lookup, roads and rain tiles."""

    def __init__(self, key: str, client: httpx.AsyncClient):
        self.key, self.client = key, client

    def _headers(self, fields: str) -> dict:
        return {"X-Goog-Api-Key": self.key, "X-Goog-FieldMask": fields}

    async def search(self, q: str, near: tuple[float, float] | None, session: str) -> list[dict]:
        body: dict = {"input": q}
        if session:
            body["sessionToken"] = session
        if near:
            center = {"latitude": near[0], "longitude": near[1]}
            body["locationBias"] = {"circle": {"center": center, "radius": 50000}}
        fields = "suggestions.placePrediction.placeId,suggestions.placePrediction.structuredFormat"
        found = await get_json(
            self.client, f"{PLACES}/places:autocomplete", headers=self._headers(fields), body=body
        )
        out = []
        for s in found.get("suggestions") or []:
            if p := s.get("placePrediction"):
                text = p.get("structuredFormat") or {}
                out.append(
                    {
                        "ref": p["placeId"],
                        "name": _dig(text, "mainText", "text") or "",
                        "detail": _dig(text, "secondaryText", "text") or "",
                    }
                )
        return out

    async def resolve(self, ref: str, session: str) -> dict:
        body = await get_json(
            self.client,
            f"{PLACES}/places/{ref}",
            {"sessionToken": session} if session else None,
            headers=self._headers("displayName,location"),
        )
        where = body["location"]
        return {
            "name": _dig(body, "displayName", "text") or "",
            "lat": where["latitude"],
            "lon": where["longitude"],
        }

    async def reverse(self, lat: float, lon: float) -> dict | None:
        params = {"latlng": f"{lat},{lon}", "key": self.key}
        body = await get_json(self.client, GEOCODE, params)
        if body.get("status") not in ("OK", "ZERO_RESULTS"):
            raise SourceError(str(body.get("status")))
        for r in body["results"]:
            if "plus_code" not in r["types"]:
                name, _, detail = r["formatted_address"].partition(", ")
                return {"name": name, "detail": detail, "area": _area(r) or name}
        return None

    async def route(self, stops: list[dict], mode: str = "drive") -> Road:
        def waypoint(s):
            return {"location": {"latLng": {"latitude": s["lat"], "longitude": s["lon"]}}}

        body = {
            "origin": waypoint(stops[0]),
            "destination": waypoint(stops[-1]),
            "intermediates": [waypoint(s) for s in stops[1:-1]],
            "travelMode": TRAVEL_MODES[mode],
            "polylineEncoding": "GEO_JSON_LINESTRING",
            "languageCode": "en",
            "units": "METRIC",
        }
        fields = (
            "routes.legs.duration,routes.legs.steps.staticDuration,"
            "routes.legs.steps.distanceMeters,routes.legs.steps.polyline,"
            "routes.legs.steps.navigationInstruction,routes.warnings"
        )
        if mode == "drive":
            body |= {"routingPreference": "TRAFFIC_AWARE_OPTIMAL",
                     "extraComputations": ["TRAFFIC_ON_POLYLINE"]}  # fmt: skip
            fields += (
                ",routes.duration,routes.staticDuration,routes.polyline,"
                "routes.travelAdvisory.speedReadingIntervals"
            )
        found = await get_json(self.client, ROUTES, headers=self._headers(fields), body=body)
        if not found.get("routes"):
            raise NoRoute
        route = found["routes"][0]
        return Road(
            legs=[_leg(leg) for leg in route["legs"]],
            traffic=_traffic(route),
            warnings=route.get("warnings") or [],
            delay=max(0, _seconds(route.get("duration")) - _seconds(route.get("staticDuration"))),
        )

    async def rain_tile(self, z: int, x: int, y: int, at: int, now: int) -> bytes:
        params = {}
        if now < at <= now + TILE_LEAD_SECONDS:
            params["forecastTime"] = f"{datetime.fromtimestamp(at, UTC):%Y-%m-%dT%H:%M:%SZ}"
        url = f"{WEATHER}/mapTypes/GLOBAL_PRECIPITATION/mapTiles/{z}/{x}/{y}"
        try:
            r = await self.client.get(
                url, params=params, headers={"X-Goog-Api-Key": self.key}, timeout=20
            )
        except httpx.HTTPError as e:
            raise SourceError(f"could not connect ({type(e).__name__})") from None
        if r.is_error:
            raise SourceError(f"HTTP {r.status_code}")
        return r.content


def _traffic(route: dict) -> list[Traffic]:
    """Only the stretches slower than usual. An interval's start is left out when it is 0."""
    line = _dig(route, "polyline", "geoJsonLinestring", "coordinates") or []
    intervals = _dig(route, "travelAdvisory", "speedReadingIntervals") or []
    out = []
    for i in intervals:
        speed = SPEEDS.get(i.get("speed", ""))
        start, end = i.get("startPolylinePointIndex", 0), i.get("endPolylinePointIndex", 0)
        if speed and end > start:
            out.append(Traffic(speed, [(lat, lon) for lon, lat in line[start : end + 1]]))
    return out


def _area(result: dict) -> str | None:
    """The part of town, or the town."""
    parts = result.get("address_components") or []
    for kind in ("neighborhood", "sublocality", "locality"):
        if found := next((p["long_name"] for p in parts if kind in p["types"]), None):
            return found
    return None


def _seconds(text: str | None) -> float:
    return float((text or "0s").rstrip("s"))


def _leg(leg: dict) -> list[Step]:
    """Step times exclude traffic, so stretch them to fill the leg's real duration."""
    steps = leg.get("steps") or []
    still = sum(_seconds(s.get("staticDuration")) for s in steps)
    stretch = _seconds(leg.get("duration")) / still if still else 1
    return [
        Step(
            points=[(lat, lon) for lon, lat in s["polyline"]["geoJsonLinestring"]["coordinates"]],
            seconds=_seconds(s.get("staticDuration")) * stretch,
            metres=s.get("distanceMeters", 0),
            instruction=_dig(s, "navigationInstruction", "instructions") or "",
            maneuver=(_dig(s, "navigationInstruction", "maneuver") or "").lower(),
        )
        for s in steps
    ]
