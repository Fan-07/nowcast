import pytest
from helpers import BASE as H0
from helpers import HOUR as H
from helpers import NOW
from helpers import columns as series
from helpers import repeat as flat
from nowcast.config import load_engine_config
from nowcast.engine.journey import Forecaster, Step, depart, departures, join, sample_indexes

CFG = load_engine_config()


def straight(km, seconds, lat=0.0, pieces=100):
    """North along a meridian: 1 degree is 111.19 km."""
    points = [(lat + km / 111.19 * k / pieces, 0.0) for k in range(pieces + 1)]
    return Step(points, seconds, km * 1000, "Go", "straight")


def test_time_and_distance_are_spread_along_the_road():
    path = join([[straight(60, 3600)], [straight(60, 7200, lat=60 / 111.19)]])
    assert path.stops == [0, 100, 200]
    assert path.seconds[50] == pytest.approx(1800) and path.seconds[150] == pytest.approx(7200)
    assert path.metres[-1] == pytest.approx(120_000)
    assert [s["index"] for s in path.steps] == [0, 100]


def test_samples_include_every_stop_and_stay_few():
    short = join([[straight(3, 300)]])
    assert sample_indexes(short) == [0, 100]
    long = join([[straight(400, 18000)], [straight(400, 18000, lat=400 / 111.19)]])
    chosen = sample_indexes(long)
    assert {0, 100, 200} <= set(chosen) and 9 <= len(chosen) <= 12


def test_a_stop_visited_twice_in_one_place_does_not_break():
    still = Step([(1.0, 1.0), (1.0, 1.0)], 0, 0)
    path = join([[straight(10, 600)], [still]])
    assert path.stops == [0, 100, 101] and sample_indexes(path)[-1] == 101


def along(*rain_from):
    """One source per sample: dry until H0 + n hours, then 2 mm/h (None: dry throughout)."""
    return Forecaster(
        [
            [
                series(
                    "a",
                    cloud_cover=flat(0, 12),
                    temperature_2m=flat(20, 12),
                    precipitation=[2 if n is not None and h - 3 > n else 0 for h in range(12)],
                )
            ]
            for n in rain_from
        ],
        CFG,
    )


def test_weather_is_read_at_the_time_of_arrival_not_departure():
    f = along(None, 1, None)
    d = depart(f, [0, H, 2 * H], {0, 2}, NOW)
    assert [s.condition for s in d.samples] == ["clear", "rain", "clear"]
    assert d.headline.starts_at == NOW + H and d.arrive == NOW + 2 * H
    assert depart(f, [0, 600, 1200], {0, 2}, NOW).headline is None


def test_labels_go_on_stops_and_where_the_weather_turns():
    f = along(None, None, 0, 0, None, None)
    d = depart(f, [H * k / 2 for k in range(1, 7)], {0, 5}, NOW)
    assert [s.badge for s in d.samples] == [True, False, True, False, True, True]


def test_departures_follow_the_local_clock():
    kathmandu = 5 * H + 45 * 60
    found = departures(along(None, None), [0, 60], {0, 1}, NOW + 1, kathmandu)
    assert [(d.at + kathmandu) % 1800 for d in found[1:4]] == [0, 0, 0]


def test_departures_stop_where_the_forecast_does():
    found = departures(along(None, 5), [0, H], {0, 1}, NOW)
    assert found[0].at == NOW and found[1].at == H0 + 1800
    assert found[-1].at == H0 + 7 * H - 1800
    assert [d.condition for d in found][-1] == "rain" and found[0].condition == "clear"
