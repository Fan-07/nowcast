"""Cross-source and cross-model agreement: a 0-100 score per hour and the exact conflicts."""

from itertools import combinations

from ..schema import (
    ComponentAgreement,
    Conflict,
    ConflictSide,
    Consensus,
    HourConsensus,
    Series,
)
from .timeline import HOUR, covering, exact, lead_hours, lead_minutes

RAIN_COMPONENTS = {"rain_chance", "rain"}
CONVECTIVE_CODES = {80, 81, 82, 95, 96, 99}  # WMO showers and thunderstorms


def _pressure_change(s: Series, t: int) -> float | None:
    a, b = exact(s, t - 2 * HOUR), exact(s, t)
    if not a or not b or a.pressure is None or b.pressure is None:
        return None
    return round(b.pressure - a.pressure, 2)


def _field(name: str):
    return lambda s, t: getattr(r, name) if (r := covering(s, t)) else None


COMPONENTS = {
    "rain_chance": _field("precipitation_probability"),
    "rain": _field("precipitation"),
    "gusts": _field("wind_gusts_10m"),
    "pressure_change": _pressure_change,
    "temperature": _field("temperature_2m"),
}


def score_consensus(series: list[Series], now: int, cfg: dict) -> Consensus:
    hours = []
    for t in lead_hours(now, cfg["window"]["lead_hours"]):
        breakdown, total, weight = {}, 0.0, 0.0
        for name, read in COMPONENTS.items():
            values = {s.label: v for s in series if (v := read(s, t)) is not None}
            if len(values) < 2:
                continue
            pairs = [abs(a - b) for a, b in combinations(values.values(), 2)]
            rule = cfg["consensus"][name]
            agreement = 100 * max(0.0, 1 - sum(pairs) / len(pairs) / rule["full_disagreement"])
            breakdown[name] = ComponentAgreement(
                agreement=round(agreement), spread=round(max(pairs), 2), values=values
            )
            total += rule["weight"] * agreement
            weight += rule["weight"]
        # Without at least one rain component the score would say nothing about the weather
        # that matters most here, so the hour stays unscored.
        comparable = RAIN_COMPONENTS & breakdown.keys()
        hours.append(
            HourConsensus(
                valid_at=t,
                lead_minutes=lead_minutes(t, now),
                score=round(total / weight) if comparable else None,
                breakdown=breakdown,
            )
        )
    scores = [h.score for h in hours if h.score is not None]
    return Consensus(
        consensus_score=min(scores) if scores else None,
        sources=list(dict.fromkeys(s.label for s in series)),
        hours=hours,
    )


def join_names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _convective(s: Series, t: int) -> bool:
    r = covering(s, t)
    return bool(r) and ((r.showers or 0) > 0 or r.weather_code in CONVECTIVE_CODES)


def _say(sides: list[ConflictSide], unit: str) -> str:
    sep = "" if unit == "%" else " "
    return join_names([f"{s.label} ({s.value:g}{sep}{unit})" for s in sides])


def _verb(sides: list[ConflictSide], one: str, many: str) -> str:
    return one if len(sides) == 1 else many


def _when(mins: int) -> str:
    return "now" if mins == 0 else f"in {mins} min"


def find_conflicts(series: list[Series], now: int, cfg: dict) -> list[Conflict]:
    """At most one conflict per signal: the hour where the gap is widest."""
    found = []
    for signal, unit in (("rain_chance", "%"), ("rain", "mm/h"), ("gusts", "km/h")):
        rule, worst = cfg["conflicts"][signal], None
        for t in lead_hours(now, cfg["window"]["lead_hours"]):
            sides = [
                (s, ConflictSide(label=s.label, provider=s.provider, value=round(v, 1)))
                for s in series
                if (v := COMPONENTS[signal](s, t)) is not None
            ]
            if len(sides) < 2:
                continue
            values = [c.value for _, c in sides]
            gap = max(values) - min(values)
            if "gap" in rule:
                if gap < rule["gap"]:
                    continue
                middle = (max(values) + min(values)) / 2
                high = [x for x in sides if x[1].value > middle]
                low = [x for x in sides if x[1].value <= middle]
            else:
                high = [x for x in sides if x[1].value >= rule["high"]]
                low = [x for x in sides if x[1].value <= rule["low"]]
            if high and low and (worst is None or gap > worst[0]):
                worst = (gap, t, high, low)
        if not worst:
            continue
        _, t, high, low = worst
        hi, lo = [c for _, c in high], [c for _, c in low]
        kind = "convective rain" if any(_convective(s, t) for s, _ in high) else "rain"
        mins = lead_minutes(t, now)
        opening, closing = {
            "rain_chance": (
                f"{_verb(hi, 'shows', 'show')} a high chance of {kind}",
                _verb(lo, "stays", "stay") + " low",
            ),
            "rain": (f"{_verb(hi, 'shows', 'show')} {kind}", _verb(lo, "stays", "stay") + " dry"),
            "gusts": (
                f"{_verb(hi, 'shows', 'show')} much stronger gusts",
                _verb(lo, "is", "are") + " calmer",
            ),
        }[signal]
        found.append(
            Conflict(
                signal=signal,
                unit=unit,
                valid_at=t,
                lead_minutes=mins,
                high=hi,
                low=lo,
                text=f"{_say(hi, unit)} {opening} {_when(mins)}; {_say(lo, unit)} {closing}.",
            )
        )
    return found
