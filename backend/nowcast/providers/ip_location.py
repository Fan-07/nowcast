"""A rough position from the internet connection, for when the browser cannot find the device.

Keyless services, tried in turn. A page opened on this computer or on the same network reaches
us from a private address, so we look up our own public address, which is the same network.
Accurate to the town at best. When the services turn us away (they can refuse a hosting
company's addresses), the browser's time zone still names a city: rougher, but never empty.
"""

import ipaddress

import httpx

from .base import SourceError, get_json, num

ROUGH_METRES = 5000
ZONE_METRES = 300_000  # a time zone's main city: the right region, not the right town


def _public(ip: str | None) -> str | None:
    try:
        return ip if ip and ipaddress.ip_address(ip).is_global else None
    except ValueError:
        return None


async def _ipwho(client: httpx.AsyncClient, ip: str | None) -> tuple:
    body = await get_json(
        client, f"https://ipwho.is/{ip or ''}", {"fields": "success,latitude,longitude"}
    )
    if body.get("success") is False:
        raise SourceError("ipwho.is has no position for this address")
    return num(body.get("latitude")), num(body.get("longitude"))


async def _ipapi(client: httpx.AsyncClient, ip: str | None) -> tuple:
    body = await get_json(client, f"https://ipapi.co/{ip + '/' if ip else ''}json/")
    if body.get("error"):
        raise SourceError("ipapi.co has no position for this address")
    return num(body.get("latitude")), num(body.get("longitude"))


def locate_zone(zone: str | None) -> dict | None:
    """The main city of a time zone such as Asia/Kathmandu, or None."""
    from ..zones import ZONES

    if not zone or zone not in ZONES:
        return None
    lat, lon = ZONES[zone]
    city = zone.rsplit("/", 1)[-1].replace("_", " ")
    return {"lat": lat, "lon": lon, "accuracy": ZONE_METRES, "name": city}


async def locate_ip(
    client: httpx.AsyncClient, client_ip: str | None = None, zone: str | None = None
) -> dict:
    """{lat, lon, accuracy} in metres. Raises SourceError when no service and no zone knows."""
    ip, last = _public(client_ip), None
    for source in (_ipwho, _ipapi):
        try:
            lat, lon = await source(client, ip)
        except SourceError as e:
            last = e
            continue
        if lat is not None and lon is not None and (lat, lon) != (0, 0):
            return {"lat": lat, "lon": lon, "accuracy": ROUGH_METRES}
    if found := locate_zone(zone):
        return found
    raise last or SourceError("has no position for this connection")
