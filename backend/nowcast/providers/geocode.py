"""City search through Open-Meteo's keyless geocoding API."""

import httpx

from ..schema import CityChoice

URL = "https://geocoding-api.open-meteo.com/v1/search"


async def search(client: httpx.AsyncClient, query: str, count: int = 8) -> list[CityChoice]:
    query = query.strip()
    if len(query) < 2:
        return []
    r = await client.get(URL, params={"name": query, "count": count, "format": "json"})
    r.raise_for_status()
    return [
        CityChoice(
            name=p["name"],
            country=p.get("country", ""),
            admin1=p.get("admin1", ""),
            timezone=p.get("timezone", ""),
            latitude=p["latitude"],
            longitude=p["longitude"],
        )
        for p in r.json().get("results") or []
    ]
