"""One server, many phones and computers, each with its own places, trips and alerts.

Hosted, a device gets a random id in a cookie the first time it saves something, and its own
small database in data/devices/. No sign-up: the cookie is the account. Clear it and you start
fresh. Run at home, there is one device and the usual data/nowcast.db, exactly as before.

Everything that is not someone's own (the weather at a point, search, roads, radar) is answered
by one shared "hub" service, so health checks, link previews and first visits never create a
device. All devices share one connection pool, one set of weather sources and one cache of what
each source said where, so a hundred people in one town cost the free services one lookup.
"""

import asyncio
import contextvars
import dataclasses
import re
import secrets
from collections.abc import Callable
from pathlib import Path

import httpx

from .aggregator import Aggregator, SharedWeather, build_providers
from .providers.base import TIMEOUT
from .service import AGENT, NowcastService
from .store import Store

COOKIE = "nowcast_device"
VALID = re.compile(r"^[A-Za-z0-9_-]{22,64}$")
LOCAL = "local"
SHARE_MARGIN_SECONDS = 30  # shared weather is reused for a little under one poll interval

current: contextvars.ContextVar[NowcastService] = contextvars.ContextVar("device")


class TooMany(Exception):
    pass


def new_id() -> str:
    return secrets.token_urlsafe(16)


class Devices:
    """The service for each device, made the first time it saves something and kept running."""

    def __init__(self, make: Callable[[str], NowcastService], limit: int, single: bool):
        self.make, self.limit, self.single = make, limit, single
        self.base = None  # the settings everything shares (ports, keys, tunnel)
        self.hub: NowcastService | None = None  # answers whatever is nobody's own
        self.services: dict[str, NowcastService] = {}
        self.poll = True
        self._lock = asyncio.Lock()
        self._started = False
        self._client: httpx.AsyncClient | None = None

    @classmethod
    def only(cls, service: NowcastService) -> "Devices":
        """Everything goes to the one service given (at home, and in tests)."""
        devices = cls(lambda _: service, 1, single=True)
        devices.services[LOCAL] = service
        devices.base = service.settings
        devices.hub = service
        return devices

    @classmethod
    def hosted(cls, settings, cfg: dict, client: httpx.AsyncClient | None = None) -> "Devices":
        folder = Path(settings.db_path).parent / "devices"
        own = client is None
        client = client or httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": AGENT})
        providers = build_providers(settings)
        shared = SharedWeather(max(60, settings.poll_minutes * 60 - SHARE_MARGIN_SECONDS))
        max_age = cfg["window"]["max_age_hours"]

        def service(mine, store: Store) -> NowcastService:
            weather = Aggregator(providers, max_age, client, shared)
            return NowcastService(mine, store, cfg, aggregator=weather, client=client)

        def make(device: str) -> NowcastService:
            folder.mkdir(parents=True, exist_ok=True)
            mine = dataclasses.replace(settings, db_path=folder / f"{device}.db")
            return service(mine, Store(mine.db_path))

        devices = cls(make, settings.max_devices, single=False)
        devices.base = settings
        devices._client = client if own else None
        # The hub keeps nothing: its database lives in memory and stays empty. Its folder is
        # the devices' one, so it hands out the same push key they sign with.
        devices.hub = service(
            dataclasses.replace(settings, db_path=folder / "hub.db"), Store(":memory:")
        )
        for known in sorted(folder.glob("*.db")) if folder.exists() else []:
            if VALID.match(known.stem):
                devices.services[known.stem] = make(known.stem)  # keeps their alerts going
        return devices

    def known(self, device: str) -> NowcastService | None:
        return self.services[LOCAL] if self.single else self.services.get(device)

    async def get(self, device: str) -> NowcastService:
        """The device's own service, made now if it is new."""
        key = LOCAL if self.single else device
        if key in self.services:
            return self.services[key]
        async with self._lock:
            if key not in self.services:
                if len(self.services) >= self.limit:
                    raise TooMany
                service = self.make(key)
                if self._started:
                    await service.start(poll=self.poll)
                self.services[key] = service
        return self.services[key]

    def _all(self) -> list[NowcastService]:
        everyone = list(self.services.values())
        return everyone + [self.hub] if self.hub and self.hub not in everyone else everyone

    async def start(self, poll: bool = True) -> None:
        self.poll, self._started = poll, True
        for service in self._all():
            await service.start(poll=poll)

    async def stop(self) -> None:
        for service in self._all():
            await service.stop()
            if not self.single:  # at home the caller made the store and closes it
                service.store.close()
        if self._client:
            await self._client.aclose()


class Current:
    """Stands in for the request's own service, so the routes read as if there were one."""

    def __getattr__(self, name: str):
        return getattr(current.get(), name)
