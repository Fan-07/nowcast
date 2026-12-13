"""Place search (Photon) and roads (OSRM) from OpenStreetMap data. Needs no key.

The main OSRM demo server only knows cars, so bikes and walking use the FOSSGIS servers."""

import httpx

from ..engine.journey import Road, Step
from ..errors import NoRoute
from .base import SourceError, get_json


def _describe(p: dict) -> tuple[str, str]:
    street = " ".join(filter(None, (p.get("housenumber"), p.get("street"))))
    parts = [p.get("name"), street, p.get("locality"), p.get("district"), p.get("city"),
             p.get("county"), p.get("state"), p.get("country")]  # fmt: skip
    parts = list(dict.fromkeys(x for x in parts if x))
    return (parts[0] if parts else "", ", ".join(parts[1:4]))


BIKE = "https://routing.openstreetmap.de/routed-bike"
FOOT = "https://routing.openstreetmap.de/routed-foot"


class OpenMaps:
    def __init__(
        self, photon: str, osrm: str, client: httpx.AsyncClient, bike: str = BIKE, foot: str = FOOT
    ):
        self.photon, self.client = photon, client
        self.routers = {"drive": osrm, "bicycle": bike, "walk": foot}

    async def search(self, q: str, near: tuple[float, float] | None, session: str) -> list[dict]:
        params: dict = {"q": q, "limit": 6, "lang": "en"}
        if near:
            params |= {"lat": near[0], "lon": near[1]}
        body = await get_json(self.client, f"{self.photon}/api", params)
        out, seen = [], set()
        for f in body.get("features") or []:
            name, detail = _describe(f["properties"])
            if not name or (name, detail) in seen:
                continue
            seen.add((name, detail))
            lon, lat = f["geometry"]["coordinates"]
            out.append({"name": name, "detail": detail, "lat": lat, "lon": lon})
        return out

    async def resolve(self, ref: str, session: str) -> dict:
        raise SourceError("has nothing to look up")  # search results already carry a position

    async def reverse(self, lat: float, lon: float) -> dict | None:
        params = {"lat": lat, "lon": lon, "lang": "en"}
        body = await get_json(self.client, f"{self.photon}/reverse", params)
        for f in body.get("features") or []:
            name, detail = _describe(f["properties"])
            if name:
                p = f["properties"]
                area = p.get("city") or p.get("district") or p.get("county") or name
                return {"name": name, "detail": detail, "area": area}
        return None

    async def route(self, stops: list[dict], mode: str = "drive") -> Road:
        where = ";".join(f"{s['lon']},{s['lat']}" for s in stops)
        try:
            body = await get_json(
                self.client,
                f"{self.routers[mode]}/route/v1/driving/{where}",
                {"overview": "false", "steps": "true", "geometries": "geojson"},
            )
        except SourceError as e:
            if str(e).startswith("HTTP 400"):  # its way of saying no road connects these
                raise NoRoute from None
            raise
        if not body.get("routes"):
            raise NoRoute
        return Road([[_step(s) for s in leg["steps"]] for leg in body["routes"][0]["legs"]])


def _step(s: dict) -> Step:
    kind, side = s["maneuver"]["type"], s["maneuver"].get("modifier", "")
    road = s.get("name") or s.get("ref") or ""
    onto = f" onto {road}" if road else ""
    if kind == "depart":
        text, icon = f"Head out on {road}" if road else "Head out", "depart"
    elif kind == "arrive":
        text, icon = "Arrive", "destination"
    elif kind in ("roundabout", "rotary"):
        n = s["maneuver"].get("exit")
        text = f"At the roundabout, take exit {n}{onto}" if n else f"Enter the roundabout{onto}"
        icon = "roundabout"
    elif kind in ("exit roundabout", "exit rotary"):
        text, icon = f"Leave the roundabout{onto}", "roundabout"
    elif side == "uturn":
        text, icon = f"Make a U-turn{onto}", "uturn"
    elif side in ("", "straight"):
        text, icon = f"Continue{onto}", "straight"
    else:
        verb = {"fork": "Keep", "merge": "Merge", "on ramp": "Take the ramp",
                "off ramp": "Take the exit"}.get(kind, "Turn")  # fmt: skip
        way = side.removeprefix("sharp ").removeprefix("slight ")
        text = f"{'Bear' if verb == 'Turn' and side.startswith('slight') else verb} {way}{onto}"
        icon = f"{side.replace(' ', '_')}"
    return Step(
        points=[(lat, lon) for lon, lat in s["geometry"]["coordinates"]],
        seconds=s["duration"],
        metres=s["distance"],
        instruction=text,
        maneuver=icon,
    )
