"""Builds the compact facts each local model sees. Unknown values are left out, not zeroed."""

from ..engine.rules import window_rain_chance
from ..engine.timeline import covering, lead_hours, lead_minutes, usable
from ..schema import Series, SpotAnalysis

FIELDS = {
    "temperature_2m": "temperature_c",
    "precipitation": "rain_mm_per_hour",
    "precipitation_probability": "rain_chance_pct",
    "showers": "showers_mm_per_hour",
    "wind_speed_10m": "wind_km_per_hour",
    "wind_gusts_10m": "gusts_km_per_hour",
    "pressure": "pressure_hpa",
    "cape": "cape_j_per_kg",
    "visibility": "visibility_m",
}


def describe(code: int | None) -> str | None:
    if code is None:
        return None
    for limit, words in (
        (0, "clear"),
        (2, "partly cloudy"),
        (3, "overcast"),
        (48, "fog"),
        (55, "drizzle"),
        (57, "freezing drizzle"),
        (65, "rain"),
        (67, "freezing rain"),
        (77, "snow"),
        (82, "rain showers"),
        (86, "snow showers"),
        (95, "thunderstorm"),
        (99, "thunderstorm with hail"),
    ):
        if code <= limit:
            return words
    return None


def _hours(s: Series, now: int, cfg: dict) -> list[dict]:
    out = []
    for t in lead_hours(now, cfg["window"]["lead_hours"]):
        if r := covering(s, t):
            row = {"in_minutes": lead_minutes(t, now), "weather": describe(r.weather_code)}
            row |= {name: getattr(r, attr) for attr, name in FIELDS.items()}
            out.append({k: v for k, v in row.items() if v is not None})
    return out


def _largest_changes(analysis: SpotAnalysis, key: str) -> dict:
    out: dict = {}
    for d in analysis.deltas:
        if d.series_key == key and d.change:
            slot = out.setdefault(d.signal, {})
            window = f"{d.window_hours}h"
            if abs(d.change) > abs(slot.get(window, 0)):
                slot[window] = d.change
    return out


def build_facts(
    spot_name: str, series: list[Series], analysis: SpotAnalysis, now: int, cfg: dict
) -> dict:
    series = usable(series, now, cfg)
    return {
        "spot": spot_name,
        "window_hours": cfg["window"]["lead_hours"],
        "sources": [
            {
                "name": s.label,
                "hours": _hours(s, now, cfg),
                "largest_changes": _largest_changes(analysis, s.key),
            }
            for s in series
        ],
        "shifts_detected": [
            {
                "signal": e.signal,
                "change": e.change,
                "unit": e.unit,
                "over_hours": e.window_hours,
                "eta_minutes": e.eta_minutes,
                "shown_by": [m.label for m in e.models_agree],
                "not_shown_by": e.models_disagree,
            }
            for e in analysis.shifts
        ],
        "consensus_score": analysis.consensus.consensus_score,
        "conflicts": [c.text for c in analysis.conflicts],
        "engine_risk_level": analysis.rules.risk_level if analysis.rules else None,
    }


def chance_range(series: list[Series], now: int, cfg: dict) -> tuple[int, int]:
    """The lowest and highest peak rain chance any source gives; the models must stay inside."""
    chances = window_rain_chance(usable(series, now, cfg), now, cfg)
    return (round(min(chances)), round(max(chances))) if chances else (0, 100)
