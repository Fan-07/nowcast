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


class SharedWeather:
    """What each source said about a spot, for every device on one server: two people a few
    hundred metres apart are on the same forecast grid cell, and the free services have daily
    limits that one server shares. Keyed by source and position to about 1 km."""

    def __init__(self, fresh_seconds: float):
        self.fresh = fresh_seconds
        self.found: dict[tuple[str, float, float], tuple[int, list[Series]]] = {}

    @staticmethod
    def key(source: str, spot: Spot) -> tuple[str, float, float]:
        return source, round(spot.latitude, 2), round(spot.longitude, 2)

    def get(self, source: str, spot: Spot, now: int) -> list[Series] | None:
        hit = self.found.get(self.key(source, spot))
        if not hit or now - hit[0] >= self.fresh:
            return None
        return [s.model_copy(update={"spot_id": spot.id}) for s in hit[1]]

    def put(self, source: str, spot: Spot, now: int, series: list[Series]) -> None:
        if len(self.found) > 5000:  # keep memory flat: drop what has gone stale
            self.found = {k: v for k, v in self.found.items() if now - v[0] < self.fresh}
        self.found[self.key(source, spot)] = (now, series)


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
        shared: SharedWeather | None = None,
    ):
        self.providers = providers
        self.max_age = max_age_hours * HOUR
        self.client = client
        self.shared = shared
        self.last_good: dict[tuple[int, str], Series] = {}
        self.status: dict[str, dict] = {
            p.name: {"ok": None, "error": None, "at": None} for p in providers
        }

    def seed(self, series: list[Series]) -> None:
        """Restores last good data saved before a restart."""
        for s in series:
            self.last_good.setdefault((s.spot_id, s.key), s)

    async def _ask(self, client, provider: Provider, spots: list[Spot], now: int) -> list[Series]:
        """One source, for the spots the shared cache does not already know."""
        if not self.shared:
            return await provider.fetch(client, spots, now)
        out, missing = [], []
        for spot in spots:
            known = self.shared.get(provider.name, spot, now)
            if known is None:
                missing.append(spot)
            else:
                out += known
        if missing:
            try:
                found = await provider.fetch(client, missing, now)
            except Exception:
                if not out:
                    raise
                found = []
            for spot in missing:
                mine = [s for s in found if s.spot_id == spot.id]
                if mine:
                    self.shared.put(provider.name, spot, now, mine)
            out += found
        return out

    async def _all(self, spots: list[Spot], now: int) -> list:
        client = self.client or httpx.AsyncClient(timeout=TIMEOUT)
        try:
            return await asyncio.gather(
                *(self._ask(client, p, spots, now) for p in self.providers),
                return_exceptions=True,
            )
        finally:
            if self.client is None:
                await client.aclose()

    async def fetch(self, spots: list[Spot], now: int) -> dict[int, list[Series]]:
        """Weather for points nobody saved (samples along a road). Not kept as last good."""
        results = await self._all(spots, now)
        out: dict[int, list[Series]] = {s.id: [] for s in spots}
        for result in results:
            if not isinstance(result, BaseException):
                for s in result:
                    out[s.spot_id].append(s)
        return out

    def forget(self, spot_id: int) -> None:
        self.last_good = {k: v for k, v in self.last_good.items() if k[0] != spot_id}

    async def refresh(self, spots: list[Spot], now: int) -> dict[int, list[Series]]:
        results = await self._all(spots, now)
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
