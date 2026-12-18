"""Rate-of-change detection: exact 1 h and 2 h changes, per source, per hour ahead."""

from ..schema import Delta, Series
from .timeline import HOUR, exact, lead_hours, lead_minutes

DAY = 24 * HOUR
OTHER_DAYS = (1, 2, -1)  # same clock hours tomorrow, the day after, yesterday

# signal -> (Reading attribute, unit)
SIGNALS = {
    "pressure": ("pressure", "hPa"),
    "rain": ("precipitation", "mm/h"),
    "rain_chance": ("precipitation_probability", "points"),
    "gusts": ("wind_gusts_10m", "km/h"),
    "cape": ("cape", "J/kg"),
}


def crosses(change: float, threshold: float) -> bool:
    """Negative thresholds are falls, positive ones rises."""
    return change >= threshold if threshold > 0 else change <= threshold


def _change(series: Series, attr: str, t: int, window: int) -> tuple:
    before, after = (
        getattr(r, attr) if (r := exact(series, at)) else None for at in (t - window * HOUR, t)
    )
    known = before is not None and after is not None
    return before, after, round(after - before, 2) if known else None


def daily_cycle(series: Series, attr: str, t: int, window: int) -> float | None:
    """The change over the same clock hours on other days, the gentlest one found.

    Pressure rises and falls by a few hPa every day on its own (most in the tropics). The same
    hours on another day show that rhythm; a passing front shows on one day only, so the
    gentlest of them is the safest guess at the rhythm alone.
    """
    seen = [
        c for k in OTHER_DAYS if (c := _change(series, attr, t + k * DAY, window)[2]) is not None
    ]
    return min(seen, key=abs) if seen else None


def compute_deltas(series: Series, now: int, cfg: dict) -> list[Delta]:
    out = []
    for signal, (attr, unit) in SIGNALS.items():
        rule = cfg["signals"][signal]
        for t in lead_hours(now, cfg["window"]["lead_hours"]):
            for window in (1, 2):
                before, after, change = _change(series, attr, t, window)
                known = change is not None
                cycle = daily_cycle(series, attr, t, window) if rule.get("daily_cycle") else None
                # Only a usual fall is taken off: a day that is merely steadier than usual is
                # not a drop.
                usual = min(cycle, 0.0) if cycle is not None else 0.0
                judged = round(change - usual, 2) if known else None
                out.append(
                    Delta(
                        series_key=series.key,
                        label=series.label,
                        signal=signal,
                        unit=unit,
                        window_hours=window,
                        valid_at=t,
                        lead_minutes=lead_minutes(t, now),
                        before=before,
                        after=after,
                        change=change,
                        daily_cycle=cycle,
                        flagged=known
                        and window == rule["window_hours"]
                        and crosses(judged, rule["change"]),
                    )
                )
    return out
