"""The deterministic advisory. Always available; also the floor under the local models."""

from ..schema import (
    RISK_ORDER,
    Assessment,
    Conflict,
    HourRisk,
    Reading,
    RiskLevel,
    Series,
    ShiftDetected,
)
from .consensus import join_names
from .timeline import covering, lead_hours, lead_minutes

SIGNAL_WORDS = {
    "pressure": "a rapid pressure drop",
    "rain": "a jump in rain",
    "rain_chance": "a jump in rain chance",
    "gusts": "a spike in gusts",
    "cape": "a surge in storm energy",
}
SEVERE_CODES = {96, 99}  # thunderstorm with hail
WARNING_CODES = {56, 57, 66, 67, 75, 82, 86, 95}  # freezing rain, heavy snow/showers, thunder


def reading_level(r: Reading, cfg: dict) -> int:
    values = {
        "rain": r.precipitation,
        "rain_chance": r.precipitation_probability,
        "gusts": r.wind_gusts_10m,
    }
    level = 0
    for i, name in enumerate(RISK_ORDER[1:], start=1):
        if any((values[k] or 0) >= limit for k, limit in cfg["risk"][name].items()):
            level = i
    if r.weather_code in SEVERE_CODES:
        level = 3
    elif r.weather_code in WARNING_CODES:
        level = max(level, 2)
    return level


def combine_levels(levels: list[int]) -> int:
    """Highest level two sources reach; a lone higher source counts one level lower."""
    ranked = sorted(levels, reverse=True)
    if len(ranked) < 2:
        return ranked[0] if ranked else 0
    return max(ranked[1], ranked[0] - 1, 1 if ranked[0] else 0)


def hourly_levels(series: list[Series], now: int, cfg: dict) -> list[HourRisk]:
    """The combined level for each hour of the window (shifts not included)."""
    return [
        HourRisk(
            valid_at=t,
            lead_minutes=lead_minutes(t, now),
            level=RISK_ORDER[
                combine_levels([reading_level(r, cfg) for s in series if (r := covering(s, t))])
            ],
        )
        for t in lead_hours(now, cfg["window"]["lead_hours"])
    ]


def window_rain_chance(series: list[Series], now: int, cfg: dict) -> list[float]:
    """Each source's peak rain chance in the window (100/0 from amounts if it gives none)."""
    out = []
    for s in series:
        rows = [r for t in lead_hours(now, cfg["window"]["lead_hours"]) if (r := covering(s, t))]
        chances = [
            r.precipitation_probability for r in rows if r.precipitation_probability is not None
        ]
        amounts = [r.precipitation for r in rows if r.precipitation is not None]
        if chances:
            out.append(max(chances))
        elif amounts:
            out.append(100.0 if max(amounts) >= 0.2 else 0.0)
    return out


def discrepancy_note(series: list[Series], conflicts: list[Conflict], hours: int) -> str:
    if conflicts:
        return conflicts[0].text
    names = list(dict.fromkeys(s.label for s in series))
    if len(names) < 2:
        return f"Only {names[0]} is reporting, so there is nothing to compare it with."
    return f"{join_names(names)} broadly agree on the next {hours} hours."


def summary(level: RiskLevel, eta: int | None, reasons: list[str], hours: int) -> str:
    if level == "clear":
        return f"No significant change expected in the next {hours} hours."
    when = "now" if not eta else f"starting in about {eta} min"
    advice = {
        "watch": "keep an eye on conditions",
        "warning": "plan to be under cover",
        "severe": "stay indoors and avoid travel",
    }[level]
    return f"Expect {join_names(reasons)} {when}; {advice}."


def assess(
    series: list[Series],
    shifts: list[ShiftDetected],
    conflicts: list[Conflict],
    now: int,
    cfg: dict,
) -> Assessment:
    hours = cfg["window"]["lead_hours"]
    level, eta, window = 0, None, []
    for t in lead_hours(now, hours):
        rows = [r for s in series if (r := covering(s, t))]
        here = combine_levels([reading_level(r, cfg) for r in rows])
        if here and eta is None:
            eta = lead_minutes(t, now)
        level = max(level, here)
        window += rows
    reasons = _reasons(window, level, cfg) if level else []
    if shifts:
        first = min(s.eta_minutes for s in shifts)
        eta = first if eta is None else min(eta, first)
        if level == 0:
            level, reasons = 1, [SIGNAL_WORDS[s.signal] for s in shifts]
    risk = RISK_ORDER[level]
    chances = window_rain_chance(series, now, cfg)
    return Assessment(
        risk_level=risk,
        shift_eta_minutes=eta if level else None,
        rain_probability_adjusted=round(sum(chances) / len(chances)) if chances else 0,
        source_discrepancy_note=discrepancy_note(series, conflicts, hours),
        actionable_summary=summary(risk, eta, reasons, hours),
    )


def _reasons(rows: list[Reading], level: int, cfg: dict) -> list[str]:
    """What drives the level, worded from the strongest reading of each kind."""
    codes = {r.weather_code for r in rows}
    rain = max((r.precipitation or 0 for r in rows), default=0)
    gusts = max((r.wind_gusts_10m or 0 for r in rows), default=0)
    limits = cfg["risk"][RISK_ORDER[level]]
    out = []
    if codes & {95, 96, 99}:
        out.append("thunderstorms")
    if codes & {56, 57, 66, 67}:
        out.append("freezing rain")
    if codes & {75, 86}:
        out.append("heavy snow")
    if rain >= cfg["risk"]["watch"]["rain"]:
        out.append(f"rain up to {rain:g} mm/h")
    if gusts >= limits["gusts"]:
        out.append(f"gusts up to {gusts:g} km/h")
    return out or ["possible rain"]
