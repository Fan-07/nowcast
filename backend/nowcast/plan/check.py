"""Pure plan logic: turn stops into time windows and judge each against the nowcast."""

from dataclasses import dataclass
from datetime import datetime, time, tzinfo

from ..geo import distance_km
from ..schema import RISK_ORDER, FinalAssessment, HourRisk, Spot
from .models import PlanStop, PlanWindow

HOUR = 3600
SIMULATED_LEVEL = 2  # warning


@dataclass
class SpotForecast:
    computed_at: int
    hourly: list[HourRisk]
    final: FinalAssessment | None


@dataclass
class Verdict:
    level: int
    source: str
    wet_from: int | None


def local_epoch(date: str, hhmm: str, tz: tzinfo) -> int:
    h, m = (int(x) for x in hhmm.split(":"))
    day = datetime.fromisoformat(date).date()
    return int(datetime.combine(day, time(h, m), tzinfo=tz).timestamp())


def nearest_spot(stop: PlanStop, spots: list[Spot]) -> Spot | None:
    if not spots:
        return None
    chosen = next((s for s in spots if s.id == stop.spot_id), None)
    return chosen or min(
        spots, key=lambda s: distance_km(stop.latitude, stop.longitude, s.latitude, s.longitude)
    )


def stop_name(stop: PlanStop) -> str:
    return f"{stop.place} ({stop.label})" if stop.label else stop.place


def build_windows(stops: list[PlanStop], spots: list[Spot], tz: tzinfo) -> list[PlanWindow]:
    """A window for each stay, and a transit leg for each gap between consecutive stays."""
    ordered = sorted(stops, key=lambda s: (s.date, s.time, s.id))
    out: list[PlanWindow] = []
    previous: tuple[PlanStop, int, Spot | None] | None = None
    for stop in ordered:
        start = local_epoch(stop.date, stop.time, tz)
        end = start + stop.stay_minutes * 60
        spot = nearest_spot(stop, spots)
        if previous and start > previous[1]:
            before, leg_start, before_spot = previous
            ids = list(dict.fromkeys(s.id for s in (before_spot, spot) if s))
            out.append(
                PlanWindow(
                    key=f"{stop.date}|leg|{before.id}-{stop.id}|{leg_start}-{start}",
                    kind="leg",
                    title=f"{before.place} → {stop.place}",
                    start=leg_start,
                    end=start,
                    stop_ids=[before.id, stop.id],
                    spot_ids=ids,
                    status="unknown",
                )
            )
        out.append(
            PlanWindow(
                key=f"{stop.date}|stop|{stop.id}|{start}-{end}",
                kind="stop",
                title=stop_name(stop),
                start=start,
                end=end,
                stop_ids=[stop.id],
                spot_ids=[spot.id] if spot else [],
                status="unknown",
            )
        )
        if not previous or end >= previous[1]:
            previous = (stop, end, spot)
    return out


def _overlap(a0: int, a1: int, b0: int, b1: int) -> bool:
    return a0 < b1 and b0 < a1


def judge(
    window: PlanWindow,
    forecasts: dict[int, SpotForecast],
    now: int,
    horizon: int,
    simulated: bool = False,
) -> PlanWindow:
    """Sets status, level, wet, wet_from and source on a copy of the window."""
    if window.end <= now:
        return window.model_copy(update={"status": "past"})
    if window.start >= now + horizon:
        return window.model_copy(update={"status": "later"})
    begin = max(window.start, now)
    verdicts: list[Verdict] = []
    if simulated:
        verdicts.append(Verdict(SIMULATED_LEVEL, "simulated", begin))
    known = False
    for spot_id in window.spot_ids:
        f = forecasts.get(spot_id)
        if not f:
            continue
        known = True
        for h in f.hourly:
            level = RISK_ORDER.index(h.level)
            if level and _overlap(h.valid_at - HOUR, h.valid_at, begin, window.end):
                verdicts.append(Verdict(level, "rules", max(h.valid_at - HOUR, begin)))
        final = f.final
        if final and final.method == "ensemble" and final.risk_level != "clear":
            wet_start = f.computed_at + (final.shift_eta_minutes or 0) * 60
            wet_end = f.computed_at + horizon
            if _overlap(wet_start, wet_end, begin, window.end):
                verdicts.append(
                    Verdict(RISK_ORDER.index(final.risk_level), "ensemble", max(wet_start, begin))
                )
    if not known and not verdicts:
        return window.model_copy(update={"status": "unknown"})
    if not verdicts:
        return window.model_copy(update={"status": "green", "level": "clear", "wet": False})
    top = max(v.level for v in verdicts)
    lead = min((v for v in verdicts if v.level == top), key=lambda v: (v.wet_from, v.source))
    return window.model_copy(
        update={
            "status": "amber" if top == 1 else "red",
            "level": RISK_ORDER[top],
            "wet": True,
            "wet_from": lead.wet_from,
            "source": lead.source,
        }
    )


def next_window(windows: list[PlanWindow], now: int) -> PlanWindow | None:
    """The window happening now, or else the next one to start."""
    upcoming = [w for w in windows if w.end > now]
    return min(upcoming, key=lambda w: w.start) if upcoming else None


def at(epoch: int, tz: tzinfo) -> str:
    return datetime.fromtimestamp(epoch, tz).strftime("%H:%M")


def today(now: int, tz: tzinfo) -> str:
    return datetime.fromtimestamp(now, tz).date().isoformat()
