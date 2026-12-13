import pytest
from helpers import BASE, HOUR, NOW, cfg, flat, ramp
from nowcast.engine.deltas import compute_deltas


def flagged(series, signal):
    return [d for d in compute_deltas(series, NOW, cfg()) if d.signal == signal and d.flagged]


def test_pressure_drop_of_2_4_over_2h_is_flagged():
    s = ramp("ICON", "surface_pressure", {0: 1010.0, 1: 1009.0, 2: 1007.6})
    (d,) = flagged(s, "pressure")
    assert (d.window_hours, d.change, d.valid_at, d.lead_minutes) == (2, -2.4, BASE + 2 * HOUR, 110)
    assert (d.before, d.after, d.unit) == (1010.0, 1007.6, "hPa")


def test_pressure_drop_of_1_5_is_not_flagged():
    s = ramp("ICON", "surface_pressure", {0: 1010.0, 2: 1008.5})
    assert flagged(s, "pressure") == []


def test_sea_level_pressure_used_when_no_surface_pressure():
    s = ramp("WeatherAPI", "pressure_msl", {0: 1015.0, 2: 1012.0}, surface_pressure=None)
    assert [d.change for d in flagged(s, "pressure")] == [-3.0]


@pytest.mark.parametrize(
    "signal,field,before,after,hours,hit",
    [
        ("rain", "precipitation", 0.0, 1.0, 1, True),
        ("rain", "precipitation", 0.0, 0.9, 1, False),
        ("rain_chance", "precipitation_probability", 10, 40, 2, True),
        ("rain_chance", "precipitation_probability", 10, 39, 2, False),
        ("gusts", "wind_gusts_10m", 20, 40, 1, True),
        ("gusts", "wind_gusts_10m", 20, 39, 1, False),
        ("cape", "cape", 100, 600, 2, True),
        ("cape", "cape", 100, 599, 2, False),
    ],
)
def test_thresholds(signal, field, before, after, hours, hit):
    s = ramp("GFS", field, {**{h: before for h in range(-3, 3)}, **{h: after for h in range(3, 7)}})
    hits = flagged(s, signal)
    assert bool(hits) is hit
    if hit:
        assert hits[0].window_hours == hours and hits[0].valid_at == BASE + 3 * HOUR


def test_both_windows_for_every_signal_and_hour():
    deltas = compute_deltas(flat("GFS"), NOW, cfg())
    assert len(deltas) == 5 * 4 * 2
    assert {d.window_hours for d in deltas} == {1, 2}
    assert all(d.change == 0 for d in deltas)


def test_missing_value_is_none_not_guessed():
    s = ramp("ECMWF", "cape", {1: None})
    gaps = [d for d in compute_deltas(s, NOW, cfg()) if d.signal == "cape" and d.change is None]
    # +1 h is missing: the deltas ending there (1 h, 2 h) and starting there (+2 h 1 h, +3 h 2 h)
    assert len(gaps) == 4 and not any(d.flagged for d in gaps)
