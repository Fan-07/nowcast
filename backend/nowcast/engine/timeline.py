"""Shared time lookups. Nothing here interpolates: a value exists or it is None."""

from ..schema import Reading, Series

HOUR = 3600


def lead_hours(now: int, count: int) -> list[int]:
    """The next `count` whole hours after now."""
    first = now - now % HOUR + HOUR
    return [first + i * HOUR for i in range(count)]


def exact(series: Series, t: int) -> Reading | None:
    return next((r for r in series.hourly if r.valid_at == t), None)


def covering(series: Series, t: int) -> Reading | None:
    """The reading at t, or for coarser sources the one whose step contains t."""
    step = series.step_minutes * 60
    return next((r for r in series.hourly if 0 <= r.valid_at - t < step), None)


def usable(series: list[Series], now: int, cfg: dict) -> list[Series]:
    oldest = now - cfg["window"]["max_age_hours"] * HOUR
    return [s for s in series if s.hourly and s.fetched_at >= oldest]


def lead_minutes(t: int, now: int) -> int:
    return max(0, round((t - now) / 60))
