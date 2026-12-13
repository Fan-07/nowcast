"""Rate-of-change detection: exact 1 h and 2 h changes, per source, per hour ahead."""

from ..schema import Delta, Series
from .timeline import HOUR, exact, lead_hours, lead_minutes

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


def compute_deltas(series: Series, now: int, cfg: dict) -> list[Delta]:
    out = []
    for signal, (attr, unit) in SIGNALS.items():
        rule = cfg["signals"][signal]
        for t in lead_hours(now, cfg["window"]["lead_hours"]):
            for window in (1, 2):
                before, after = (
                    getattr(r, attr) if (r := exact(series, at)) else None
                    for at in (t - window * HOUR, t)
                )
                known = before is not None and after is not None
                change = round(after - before, 2) if known else None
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
                        flagged=known
                        and window == rule["window_hours"]
                        and crosses(change, rule["change"]),
                    )
                )
    return out
