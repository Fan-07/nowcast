"""Builders for test data. Times are on whole hours so the engine's lookups line up."""

from nowcast.config import load_engine_config
from nowcast.schema import Reading, Series, Spot

HOUR = 3600
NOW = 1_800_000_000 - 1_800_000_000 % HOUR + 600  # ten minutes past an hour
BASE = NOW - NOW % HOUR  # the hour that just started


def cfg() -> dict:
    return load_engine_config()


def spot(spot_id: int = 1, name: str = "Center") -> Spot:
    return Spot(id=spot_id, city_id=1, name=name, kind="auto", latitude=52.5, longitude=13.4)


def series(
    label: str,
    rows: dict[int, dict],
    provider: str = "open_meteo",
    spot_id: int = 1,
    fetched_at: int = NOW,
    step_minutes: int = 60,
) -> Series:
    """rows: hour offset from BASE (-3..+6) -> Reading fields."""
    return Series(
        key=f"{provider}:{label.lower()}",
        provider=provider,
        model=label.lower(),
        label=label,
        spot_id=spot_id,
        fetched_at=fetched_at,
        step_minutes=step_minutes,
        hourly=[Reading(valid_at=BASE + h * HOUR, **v) for h, v in sorted(rows.items())],
    )


def flat(label: str, provider: str = "open_meteo", **fields) -> Series:
    """A source whose every hour from -3 to +6 has the same values."""
    base = {
        "temperature_2m": 10.0,
        "precipitation": 0.0,
        "precipitation_probability": 5.0,
        "surface_pressure": 1010.0,
        "wind_gusts_10m": 15.0,
        "cape": 50.0,
        "weather_code": 1,
    }
    base |= fields
    return series(label, {h: dict(base) for h in range(-3, 7)}, provider=provider)


def ramp(
    label: str, field: str, values: dict[int, float], provider: str = "open_meteo", **fields
) -> Series:
    """Like flat, but `field` takes the given values at the given hour offsets."""
    s = flat(label, provider=provider, **fields)
    for r in s.hourly:
        h = (r.valid_at - BASE) // HOUR
        if h in values:
            setattr(r, field, values[h])
    return s


def repeat(value, n: int = 12) -> list:
    return [value] * n


def columns(label: str, provider: str = "open_meteo", **fields: list) -> Series:
    """One row per hour from three hours before BASE; each field is a list of values."""
    n = max((len(v) for v in fields.values()), default=12)
    return Series(
        key=f"{provider}:{label.lower()}",
        provider=provider,
        model=label.lower(),
        label=label,
        spot_id=1,
        fetched_at=NOW,
        hourly=[
            Reading(valid_at=BASE + (h - 3) * HOUR, **{k: v[h] for k, v in fields.items()})
            for h in range(n)
        ],
    )
