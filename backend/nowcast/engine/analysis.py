"""Runs the whole deterministic engine for one spot."""

from ..schema import Series, SpotAnalysis
from .consensus import find_conflicts, score_consensus
from .deltas import compute_deltas
from .events import detect_shifts
from .rules import assess, hourly_levels
from .timeline import usable


def analyse_spot(spot_id: int, series: list[Series], now: int, cfg: dict) -> SpotAnalysis:
    series = usable(series, now, cfg)
    if not series:
        return SpotAnalysis(spot_id=spot_id, computed_at=now, has_data=False)
    deltas = [d for s in series for d in compute_deltas(s, now, cfg)]
    shifts = detect_shifts(spot_id, deltas, now)
    conflicts = find_conflicts(series, now, cfg)
    return SpotAnalysis(
        spot_id=spot_id,
        computed_at=now,
        has_data=True,
        deltas=deltas,
        consensus=score_consensus(series, now, cfg),
        conflicts=conflicts,
        shifts=shifts,
        rules=assess(series, shifts, conflicts, now, cfg),
        hourly_risk=hourly_levels(series, now, cfg),
    )
