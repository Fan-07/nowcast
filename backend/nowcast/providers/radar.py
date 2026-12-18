"""Where it is raining right now, from weather radar (RainViewer's free tiles, no key).

Radar sees rain the models can only guess at. The free service gives the last two hours of
radar, every 10 minutes, up to zoom 7 (the map stretches it beyond that). It has no forecast
frames, so this is "now", not "next hour". It wants a credit on the map, which the page shows.
"""

import httpx

from .base import SourceError, get_json

INDEX = "https://api.rainviewer.com/public/weather-maps.json"
TILE = "/256/{z}/{x}/{y}/2/1_1.png"  # 256 px, the standard colours, smoothed, snow shown
CREDIT = '<a href="https://www.rainviewer.com/">Radar by RainViewer</a>'
MAX_ZOOM = 7


async def latest(client: httpx.AsyncClient) -> dict:
    """The newest radar picture: a tile address for the map and when it was taken."""
    body = await get_json(client, INDEX)
    frames = (body.get("radar") or {}).get("past") or []
    host = body.get("host")
    if not frames or not host:
        raise SourceError("radar has no pictures right now")
    newest = max(frames, key=lambda f: f["time"])
    return {
        "tiles": f"{host}{newest['path']}{TILE}",
        "at": int(newest["time"]),
        "max_zoom": MAX_ZOOM,
        "credit": CREDIT,
    }
