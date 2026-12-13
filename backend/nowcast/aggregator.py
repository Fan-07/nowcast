"""WeatherAggregator: asks every enabled source at once and keeps each one's last good data."""

import asyncio
import logging

import httpx

from .config import Settings
from .providers.base import TIMEOUT, Provider
from .providers.google import GoogleWeather
from .providers.met_norway import MetNorway
from .providers.open_meteo import OpenMeteo
from .providers.openweathermap import OpenWeatherMap
from .providers.weatherapi import WeatherApi
from .schema import Series, Spot

log = logging.getLogger(__name__)
HOUR = 3600


def build_providers(settings: Settings) -> list[Provider]:
    """Open-Meteo and MET Norway always (both keyless); the others only when their key is set.
    Google first when keyed."""
    providers: list[Provider] = [GoogleWeather(settings.google_key)] if settings.google_key else []
    providers.append(OpenMeteo(settings.open_meteo_models))
    providers.append(MetNorway())
    if settings.weatherapi_key:
        providers.append(WeatherApi(settings.weatherapi_key))
    if settings.openweathermap_key:
        providers.append(OpenWeatherMap(settings.openweathermap_key))
    return providers


class Aggregator:
    def __init__(
        self,
        providers: list[Provider],
        max_age_hours: float = 3,
        client: httpx.AsyncClient | None = None,
    ):
        self.providers = providers
        self.max_age = max_age_hours * HOUR
        self.client = client
        self.last_good: dict[tuple[int, str], Series] = {}
        self.status: dict[str, dict] = {
            p.name: {"ok": None, "error": None, "at": None} for p in providers
        }

    def seed(self, series: list[Series]) -> None:
        """Restores last good data saved before a restart."""
        for s in series:
            self.last_good.setdefault((s.spot_id, s.key), s)

    async def fetch(self, spots: list[Spot], now: int) -> dict[int, list[Series]]:
        """Weather for points nobody saved (samples along a road). Not kept as last good."""
        client = self.client or httpx.AsyncClient(timeout=TIMEOUT)
        try:
            results = await asyncio.gather(
                *(p.fetch(client, spots, now) for p in self.providers), return_exceptions=True
            )
        finally:
            if self.client is None:
                await client.aclose()
        out: dict[int, list[Series]] = {s.id: [] for s in spots}
        for result in results:
            if not isinstance(result, BaseException):
                for s in result:
                    out[s.spot_id].append(s)
        return out

    def forget(self, spot_id: int) -> None:
        self.last_good = {k: v for k, v in self.last_good.items() if k[0] != spot_id}

    async def refresh(self, spots: list[Spot], now: int) -> dict[int, list[Series]]:
        client = self.client or httpx.AsyncClient(timeout=TIMEOUT)
        try:
            results = await asyncio.gather(
                *(p.fetch(client, spots, now) for p in self.providers), return_exceptions=True
            )
        finally:
            if self.client is None:
                await client.aclose()
        for provider, result in zip(self.providers, results):
            if isinstance(result, BaseException):
                log.warning("%s failed: %s", provider.name, result)
                self.status[provider.name] = {"ok": False, "error": _short(result), "at": now}
                continue
            self.status[provider.name] = {"ok": True, "error": None, "at": now}
            for s in result:
                self.last_good[(s.spot_id, s.key)] = s
        wanted = {s.id for s in spots}
        self.last_good = {
            k: s for k, s in self.last_good.items() if now - s.fetched_at <= self.max_age
        }
        out: dict[int, list[Series]] = {s.id: [] for s in spots}
        for (spot_id, _), s in sorted(self.last_good.items()):
            if spot_id in wanted:
                out[spot_id].append(s)
        return out


def _short(error: BaseException) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code}"
    return (type(error).__name__ + (f": {error}" if str(error) else ""))[:160]
