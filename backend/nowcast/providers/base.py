"""What every weather source adapter provides."""

from typing import Protocol

import httpx

from ..schema import Reading, Series, Spot

TIMEOUT = httpx.Timeout(20.0, connect=10.0)


class Provider(Protocol):
    name: str

    async def fetch(self, client: httpx.AsyncClient, spots: list[Spot], now: int) -> list[Series]:
        """Series for as many of the spots as it can. Raise only if nothing could be fetched."""
        ...


def current_from(rows: list[Reading], now: int) -> Reading | None:
    """The latest row at or before now."""
    past = [r for r in rows if r.valid_at <= now]
    return max(past, key=lambda r: r.valid_at) if past else None


def num(value) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None
