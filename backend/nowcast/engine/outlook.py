"""One plain answer per hour from every source: what the sky does, and whether it matters.

Everything the page shows and every alert is built from these, so they can never disagree.
"""

from statistics import mean, median, median_low
from typing import Literal

from pydantic import BaseModel

from ..schema import RISK_ORDER, FinalAssessment, Reading, Series
from .rules import reading_level
from .timeline import HOUR, covering

Condition = Literal[
    "clear", "partly", "cloudy", "fog", "wind", "rain", "heavy_rain", "snow", "storm"
]
RANK = {"wind": 1, "rain": 1, "snow": 2, "heavy_rain": 2, "storm": 3}  # conditions worth a warning
WARNING = RISK_ORDER.index("warning")
STORM_CODES = {95, 96, 99}
SNOW_CODES = {71, 73, 75, 77, 85, 86}
FOG_CODES = {45, 48}
QUARTER = 900
HEAVY_DAY_MM = 25


class Outlook(BaseModel):
    at: int  # start of the hour
    condition: Condition
    temperature: float | None = None
    rain: float = 0  # mm/h
    chance: int | None = None
    cloud: int | None = None
    is_day: bool = True
    feels_like: float | None = None
    humidity: int | None = None
    pressure: int | None = None
    uv: int | None = None
    wind: int | None = None
    gusts: int | None = None
    wind_from: int | None = None
    visibility_km: int | None = None


def rank(o: Outlook) -> int:
    return RANK.get(o.condition, 0)


def _wet_level(r: Reading, cfg: dict) -> int:
    """Risk level from rain and storms; wind counts only once it is squall strength."""
    if (r.wind_gusts_10m or 0) < cfg["risk"]["warning"]["gusts"]:
        r = r.model_copy(update={"wind_gusts_10m": None})
    return reading_level(r, cfg)


def _models_expect_rain(a: FinalAssessment | None) -> bool:
    return bool(
        a
        and a.method == "ensemble"
        and a.risk_level != "clear"
        and a.rain_probability_adjusted >= 50
    )


def _wet_condition(rows: list[Reading], cfg: dict, a: FinalAssessment | None) -> Condition | None:
    """Rain, snow, storm or squall when at least half the sources show it, when any one shows
    it at warning strength, or when the local models side with a minority."""
    levels = [_wet_level(r, cfg) for r in rows]
    wet = [r for r, level in zip(rows, levels) if level]
    if not wet:
        return None
    if len(wet) * 2 < len(rows) and max(levels) < WARNING and not _models_expect_rain(a):
        return None
    if any(r.weather_code in STORM_CODES for r in wet):
        return "storm"
    if sum(r.weather_code in SNOW_CODES for r in wet) * 2 >= len(wet):
        return "snow"
    falling = [r.precipitation or 0 for r in wet]
    if not any(falling) and not any((r.precipitation_probability or 0) >= 50 for r in wet):
        return "wind"
    return "heavy_rain" if max(falling) >= cfg["risk"]["warning"]["rain"] else "rain"


def _sky(rows: list[Reading]) -> Condition:
    codes = [r.weather_code for r in rows if r.weather_code is not None]
    if codes and sum(c in FOG_CODES for c in codes) * 2 > len(codes):
        return "fog"
    cover = _middle(rows, "cloud_cover")
    if cover is None:
        code = median_low(codes) if codes else 0
        cover = 0 if code == 0 else 50 if code <= 2 else 100
    return _cover(cover)


def day_condition(code: int | None, chance: float | None, rain: float | None, cloud: float | None):
    """One picture for a whole day. A day's weather code is its single worst hour, so it only
    decides between kinds of rain; a foggy dawn does not make a foggy day."""
    if (chance if chance is not None else 100) >= 50 and (rain or 0) >= 0.5:
        if code in STORM_CODES:
            return "storm"
        if code in SNOW_CODES:
            return "snow"
        return "heavy_rain" if rain >= HEAVY_DAY_MM else "rain"
    return _cover(cloud if cloud is not None else 50)


def _cover(cloud: float) -> Condition:
    return "clear" if cloud < 25 else "partly" if cloud < 70 else "cloudy"


def _middle(rows: list[Reading], field: str) -> float | None:
    values = [v for r in rows if (v := getattr(r, field)) is not None]
    return median(values) if values else None


def _whole(v: float | None) -> int | None:
    return None if v is None else round(v)


def _tenth(v: float | None) -> float | None:
    """A median of two readings can come out as 6.300000000000001."""
    return None if v is None else round(v, 1)


def outlook_at(
    series: list[Series], t: int, cfg: dict, assessment: FinalAssessment | None = None
) -> Outlook | None:
    """The hour starting at t. None when no source reaches that far.

    Rain, gusts and weather codes describe the hour ending at their timestamp; temperature and
    the rest are the moment itself.
    """
    during = [r for s in series if (r := covering(s, t + HOUR))]
    moment = [r for s in series if (r := covering(s, t))] or during
    if not during:
        return None
    chances = [
        r.precipitation_probability for r in during if r.precipitation_probability is not None
    ]
    day = _middle(moment, "is_day")
    visibility = _middle(moment, "visibility")
    return Outlook(
        at=t,
        condition=_wet_condition(during, cfg, assessment) or _sky(moment),
        temperature=_tenth(_middle(moment, "temperature_2m")),
        rain=round(mean(r.precipitation or 0 for r in during), 1),
        chance=round(mean(chances)) if chances else None,
        cloud=_whole(_middle(moment, "cloud_cover")),
        is_day=day is None or day >= 0.5,
        feels_like=_tenth(_middle(moment, "apparent_temperature")),
        humidity=_whole(_middle(moment, "relative_humidity_2m")),
        pressure=_whole(_middle(moment, "pressure_msl") or _middle(moment, "surface_pressure")),
        uv=_whole(_middle(moment, "uv_index")),
        wind=_whole(_middle(moment, "wind_speed_10m")),
        gusts=_whole(_middle(during, "wind_gusts_10m")),
        wind_from=_whole(_middle(moment, "wind_direction_10m")),
        visibility_km=None if visibility is None else round(visibility / 1000),
    )


def outlooks(
    series: list[Series],
    now: int,
    hours: int,
    cfg: dict,
    assessment: FinalAssessment | None = None,
) -> list[Outlook]:
    """Hour by hour from the current one. The local models only speak for the nowcast window."""
    first, out = now - now % HOUR, []
    for i in range(hours):
        voice = assessment if i <= cfg["window"]["lead_hours"] else None
        if not (o := outlook_at(series, first + i * HOUR, cfg, voice)):
            break
        out.append(o)
    if out:  # the hour in progress: use what it is doing right now
        live = [s.current for s in series if s.current]
        if (t := _middle(live, "temperature_2m")) is not None:
            out[0].temperature = _tenth(t)
    return out


def rain_onset(series: list[Series], start: int, end: int) -> int | None:
    """When rain begins between two times, from sources with 15-minute or finer detail."""
    found = []
    for s in series:
        steps = [r for r in s.minutely_15 if start < r.valid_at <= end]
        if first := next((r for r in steps if (r.precipitation or 0) >= 0.1), None):
            found.append(max(start, first.valid_at - QUARTER))
    return median_low(found) if found else None
