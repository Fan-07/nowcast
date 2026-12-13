"""Weather along a road: where you will be when, and what the sky does there at that moment."""

from dataclasses import dataclass, field
from itertools import pairwise

from pydantic import BaseModel

from ..geo import distance_km
from ..schema import Series
from .headline import Headline
from .outlook import Condition, Outlook, outlook_at, rank
from .timeline import HOUR

Point = tuple[float, float]
MIN_SPACING_KM = 5  # about one forecast grid cell; closer samples would only repeat
MAX_BETWEEN_STOPS = 10
DEPART_EVERY = 1800


@dataclass
class Step:
    points: list[Point]
    seconds: float
    metres: float
    instruction: str = ""
    maneuver: str = ""


@dataclass
class Traffic:
    """A stretch of road slower than usual right now."""

    speed: str  # "slow" or "jam"
    points: list[Point]


@dataclass
class Road:
    """One way between the stops, as the maps service gives it."""

    legs: list[list[Step]]
    traffic: list[Traffic] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    delay: float = 0  # seconds slower than with empty roads


@dataclass
class Path:
    """Every leg joined up, with the time and distance at which each point is reached."""

    points: list[Point]
    seconds: list[float]
    metres: list[float]
    stops: list[int]  # index of each stop the user named
    steps: list[dict]


def join(legs: list[list[Step]]) -> Path:
    path = Path(points=[legs[0][0].points[0]], seconds=[0.0], metres=[0.0], stops=[0], steps=[])
    for leg in legs:
        for step in leg:
            path.steps.append(
                {
                    "index": len(path.points) - 1,
                    "instruction": step.instruction,
                    "maneuver": step.maneuver,
                    "metres": round(step.metres),
                    "seconds": round(step.seconds),
                }
            )
            lengths = [distance_km(*a, *b) for a, b in pairwise(step.points)]
            total, t0, m0 = sum(lengths), path.seconds[-1], path.metres[-1]
            done = 0.0
            for point, length in zip(step.points[1:], lengths):
                done += length
                share = done / total if total else 1
                path.points.append(point)
                path.seconds.append(t0 + step.seconds * share)
                path.metres.append(m0 + step.metres * share)
            path.seconds[-1], path.metres[-1] = t0 + step.seconds, m0 + step.metres
        path.stops.append(len(path.points) - 1)
    return path


def sample_indexes(path: Path) -> list[int]:
    """Every stop, plus evenly spaced points between them."""
    spacing = max(MIN_SPACING_KM * 1000, path.metres[-1] / MAX_BETWEEN_STOPS)
    chosen = set(path.stops)
    for a, b in pairwise(path.stops):
        length = path.metres[b] - path.metres[a]
        parts = max(1, round(length / spacing))
        for k in range(1, parts):
            target = path.metres[a] + length * k / parts
            chosen.add(min(range(a, b + 1), key=lambda i: abs(path.metres[i] - target)))
    return sorted(chosen)


class SampleWeather(BaseModel):
    condition: Condition
    temperature: float | None
    is_day: bool
    badge: bool  # worth a label on the map: a stop, or where the weather turns


class Departure(BaseModel):
    at: int
    arrive: int
    condition: Condition  # the worst met on the way
    chance: int  # of rain, at its highest on the way
    headline: Headline | None
    samples: list[SampleWeather]


class Forecaster:
    """Looks up each sample's hours once, however many departures ask."""

    def __init__(self, series: list[list[Series]], cfg: dict):
        self.series, self.cfg = series, cfg
        self._seen: dict[tuple[int, int], Outlook | None] = {}

    def at(self, sample: int, t: int) -> Outlook | None:
        key = (sample, t - t % HOUR)
        if key not in self._seen:
            self._seen[key] = outlook_at(self.series[sample], key[1], self.cfg)
        return self._seen[key]


def depart(
    forecast: Forecaster, offsets: list[float], stops: set[int], at: int
) -> Departure | None:
    """Conditions met when leaving at a given time. None if any part is beyond the forecast.

    stops: which samples (by position in `offsets`) are places the user named.
    """
    met = [forecast.at(i, int(at + s)) for i, s in enumerate(offsets)]
    if any(o is None for o in met):
        return None
    worst = max(range(len(met)), key=lambda i: (rank(met[i]), -i))
    headline = None
    if rank(met[worst]):
        headline = Headline(
            kind=met[worst].condition, phase="starting", starts_at=int(at + offsets[worst]),
            severity=rank(met[worst]),
        )  # fmt: skip
    turning = {
        i for i, (a, b) in enumerate(pairwise(met), start=1)
        if a.condition != b.condition and (rank(a) or rank(b))
    }  # fmt: skip
    return Departure(
        at=at,
        arrive=int(at + offsets[-1]),
        condition=met[worst].condition,
        chance=max(o.chance or 0 for o in met),
        headline=headline,
        samples=[
            SampleWeather(
                condition=o.condition, temperature=o.temperature, is_day=o.is_day,
                badge=i in stops or i in turning,
            )
            for i, o in enumerate(met)
        ],
    )  # fmt: skip


def departures(
    forecast: Forecaster,
    offsets: list[float],
    stops: set[int],
    start: int,
    utc_offset: int = 0,
    hours: int = 12,
) -> list[Departure]:
    """Leaving at `start`, then every half hour on the local clock while the forecast lasts."""
    times = [start]
    first = start - (start + utc_offset) % DEPART_EVERY + DEPART_EVERY
    times += range(first, start + hours * HOUR, DEPART_EVERY)
    out = []
    for t in times:
        if not (d := depart(forecast, offsets, stops, t)):
            break
        out.append(d)
    return out
