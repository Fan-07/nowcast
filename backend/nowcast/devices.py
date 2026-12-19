"""One server, many phones and computers, each with its own places, trips and alerts.

Hosted, every device gets a random id in a cookie the first time it calls the API, and its own
small database in data/devices/. No sign-up: the cookie is the account. Clear it and you start
fresh. Run at home, there is one device and the usual data/nowcast.db, exactly as before.

Weather for the same spot is fetched once per device; at this size that is fine.
"""

import asyncio
import contextvars
import dataclasses
import re
import secrets
from collections.abc import Callable
from pathlib import Path

from .service import NowcastService
from .store import Store

COOKIE = "nowcast_device"
VALID = re.compile(r"^[A-Za-z0-9_-]{22,64}$")
LOCAL = "local"

current: contextvars.ContextVar[NowcastService] = contextvars.ContextVar("device")


class TooMany(Exception):
    pass


def new_id() -> str:
    return secrets.token_urlsafe(16)


class Devices:
    """The service for each device, made the first time it is needed and kept running."""

    def __init__(self, make: Callable[[str], NowcastService], limit: int, single: bool):
        self.make, self.limit, self.single = make, limit, single
        self.base = None  # the settings everything shares (ports, keys, tunnel)
        self.services: dict[str, NowcastService] = {}
        self.poll = True
        self._lock = asyncio.Lock()
        self._started = False

    @classmethod
    def only(cls, service: NowcastService) -> "Devices":
        """Everything goes to the one service given (at home, and in tests)."""
        devices = cls(lambda _: service, 1, single=True)
        devices.services[LOCAL] = service
        devices.base = service.settings
        return devices

    @classmethod
    def hosted(cls, settings, cfg: dict, client=None) -> "Devices":
        folder = Path(settings.db_path).parent / "devices"

        def make(device: str) -> NowcastService:
            folder.mkdir(parents=True, exist_ok=True)
            mine = dataclasses.replace(settings, db_path=folder / f"{device}.db")
            return NowcastService(mine, Store(mine.db_path), cfg, client=client)

        devices = cls(make, settings.max_devices, single=False)
        devices.base = settings
        for known in sorted(folder.glob("*.db")) if folder.exists() else []:
            if VALID.match(known.stem):
                devices.services[known.stem] = make(known.stem)  # keeps their alerts going
        return devices

    async def get(self, device: str) -> NowcastService:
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

    async def start(self, poll: bool = True) -> None:
        self.poll, self._started = poll, True
        for service in self.services.values():
            await service.start(poll=poll)

    async def stop(self) -> None:
        for service in self.services.values():
            await service.stop()
            if not self.single:  # at home the caller made the store and closes it
                service.store.close()


class Current:
    """Stands in for the request's own service, so the routes read as if there were one."""

    def __getattr__(self, name: str):
        return getattr(current.get(), name)
