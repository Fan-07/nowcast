"""Spot generation: a centre plus four points a fixed distance north, south, east and west."""

import math

EARTH_KM = 6371.0088
KM_PER_DEG_LAT = math.pi * EARTH_KM / 180


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(a))


def _wrap(lon: float) -> float:
    return (lon + 180) % 360 - 180


def generate_spots(lat: float, lon: float, km: float) -> list[dict]:
    dlat = km / KM_PER_DEG_LAT
    # Longitude degrees shrink towards the poles; cap the stretch so the maths stays sane there.
    dlon = km / (KM_PER_DEG_LAT * max(math.cos(math.radians(lat)), 0.01))
    points = [
        ("Center", lat, lon),
        ("North", min(lat + dlat, 90.0), lon),
        ("South", max(lat - dlat, -90.0), lon),
        ("East", lat, _wrap(lon + dlon)),
        ("West", lat, _wrap(lon - dlon)),
    ]
    return [{"name": n, "latitude": round(a, 5), "longitude": round(o, 5)} for n, a, o in points]


_zones = None


def timezone_at(lat: float, lon: float) -> str:
    """The IANA timezone at a point, looked up offline. UTC where none is known."""
    global _zones
    if _zones is None:
        from timezonefinder import TimezoneFinder

        _zones = TimezoneFinder()
    return _zones.timezone_at(lat=lat, lng=lon) or "UTC"
