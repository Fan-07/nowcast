"""What every weather source adapter provides."""

from typing import Protocol

import httpx

from ..schema import Reading, Series, Spot


class SourceError(Exception):
    """An outside service failed. The message says how, without secrets."""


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


async def get_json(
    client: httpx.AsyncClient, url: str, params: dict | None = None, *, headers=None, body=None
):
    """GET, or POST when there is a body. Raises SourceError with a short reason."""
    try:
        r = await client.request(
            "GET" if body is None else "POST",
            url,
            params=params,
            headers=headers,
            json=body,
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as e:
        raise SourceError(f"could not connect ({type(e).__name__})") from None
    try:
        answer = r.json()
    except ValueError:
        answer = None
    if r.is_error:
        detail = ""
        if isinstance(answer, dict):
            error = answer.get("error")
            detail = (
                answer.get("reason")
                or (error.get("message") if isinstance(error, dict) else error)
                or ""
            )
        raise SourceError(f"HTTP {r.status_code}" + (f": {str(detail)[:120]}" if detail else ""))
    if answer is None:
        raise SourceError("sent an unreadable response")
    return answer
