"""The single most useful sentence about a place: what changes next, and when."""

from typing import Literal

from pydantic import BaseModel

from ..schema import Series
from .outlook import Condition, Outlook, rain_onset, rank
from .timeline import HOUR

CLEAR_ENOUGH, HEAVY_CLOUD = 50, 85


class Headline(BaseModel):
    kind: Condition
    phase: Literal["starting", "ending", "lasting"]
    starts_at: int
    ends_at: int | None = None
    severity: int  # 0: worth reading, never interrupts. 1 and up: raises an alert.


def _end(hours: list[Outlook], i: int) -> int | None:
    return next((o.at for o in hours[i:] if not rank(o)), None)


def place_headline(hours: list[Outlook], series: list[Series], now: int) -> Headline | None:
    """`hours` starts with the hour in progress and covers the nowcast window."""
    if not hours:
        return None
    first = hours[0]
    coming = next((i for i, o in enumerate(hours) if i and rank(o) > rank(first)), None)
    if first.condition in ("rain", "heavy_rain"):  # this hour, but perhaps not yet
        begins = rain_onset(series, now, first.at + HOUR)
        if begins and begins > now:
            coming = 0
    if coming is not None:
        o = hours[coming]
        begins = max(o.at, now)
        if o.condition in ("rain", "heavy_rain"):
            begins = rain_onset(series, begins, o.at + HOUR) or begins
        return Headline(
            kind=o.condition,
            phase="starting",
            starts_at=begins,
            ends_at=_end(hours, coming),
            severity=rank(o),
        )
    if rank(first):
        end = _end(hours, 0)
        if end is None:
            return Headline(kind=first.condition, phase="lasting", starts_at=now, severity=0)
        return Headline(
            kind=first.condition, phase="ending", starts_at=end, ends_at=end, severity=0
        )
    if first.cloud is not None and first.cloud < CLEAR_ENOUGH:
        for o in hours[1:]:
            if (o.cloud or 0) >= HEAVY_CLOUD:
                return Headline(kind="cloudy", phase="starting", starts_at=o.at, severity=0)
    return None


WATCHED = {
    "any": {"rain", "heavy_rain", "snow", "storm", "wind"},
    "rain": {"rain", "heavy_rain", "storm"},
    "storm": {"storm"},
    "snow": {"snow"},
    "wind": {"wind", "storm"},
    "cloud": {"cloudy"},
}


def window_headline(
    hours: list[Outlook], start: int, end: int, what: str, now: int
) -> Headline | None:
    """The worst hour matching `what` inside a time window the user asked about."""
    hits = [o for o in hours if o.at < end and o.at + HOUR > start and o.condition in WATCHED[what]]
    if not hits:
        return None
    worst = max(hits, key=rank)  # the first of the worst
    return Headline(
        kind=worst.condition, phase="starting", starts_at=max(worst.at, start, now),
        ends_at=end, severity=max(1, rank(worst)),
    )  # fmt: skip
