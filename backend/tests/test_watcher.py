from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fakes import WET
from helpers import BASE, HOUR, NOW
from nowcast.engine.headline import Headline
from nowcast.watcher import next_window

ALL = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]
PARIS = ZoneInfo("Europe/Paris")
TRIP = {
    "name": "Commute",
    "stops": [
        {"name": "Home", "lat": 48.85, "lon": 2.35},
        {"name": "Work", "lat": 49.2, "lon": 2.35},
    ],
    "days": "0123456",
}


def clock_at(t):
    return f"{datetime.fromtimestamp(t, PARIS):%H:%M}"


def alerts(svc):
    return svc.state()["alerts"]


def news(kind, severity):
    return Headline(kind=kind, phase="starting", starts_at=NOW + HOUR, severity=severity)


def test_window_rolls_to_the_next_chosen_day():
    monday_noon = int(datetime(2026, 12, 14, 12, tzinfo=PARIS).timestamp())
    start, end = next_window("08:00", "09:00", "0", "Europe/Paris", monday_noon)
    assert (start - monday_noon) == 7 * 86400 - 4 * HOUR and end - start == HOUR
    start, end = next_window("23:00", "01:00", "0", "Europe/Paris", monday_noon + 12 * HOUR + 60)
    assert start < monday_noon + 12 * HOUR < end  # Monday's window is still running on Tuesday


async def test_rain_coming_raises_one_alert_that_stays_dismissed(svc, web, clock):
    web.rain = dict.fromkeys(ALL, WET)
    await svc.add_place("Home", "home", 48.85, 2.35)
    (a,) = alerts(svc)
    assert a["label"] == "Home" and a["headline"]["kind"] == "heavy_rain"
    svc.watcher.dismiss(a["id"])
    clock.now += 600
    await svc.refresh()
    assert alerts(svc) == []


async def test_good_news_clears_it_and_rain_returning_is_news_again(svc, web, clock):
    await svc.add_place("Home", "home", 48.85, 2.35)
    for rain, expected in ((WET, 1), ([0] * 12, 0), (WET, 1)):
        web.rain = dict.fromkeys(ALL, rain)
        clock.now += 600
        await svc.refresh()
        assert len(alerts(svc)) == expected


async def test_only_something_worse_speaks_again(svc):
    w = svc.watcher
    w.settle("x", 0, "Home", news("rain", 1), NOW + HOUR)
    first = svc.store.alert("x")
    w.settle("x", 0, "Home", news("rain", 1), NOW + 2 * HOUR)
    assert svc.store.alert("x")["id"] == first["id"]
    w.settle("x", 0, "Home", news("storm", 3), NOW + HOUR)
    assert svc.store.alert("x")["id"] != first["id"]
    w.settle("x", 0, "Home", None, NOW + HOUR, pending=True)
    assert svc.store.alert("x")  # still waiting for the local models


@pytest.mark.parametrize(("kind", "count"), [("rain", 1), ("snow", 0)])
async def test_a_custom_window_watches_for_its_own_condition(svc, web, kind, count):
    web.rain = dict.fromkeys(ALL, WET)
    place = await svc.add_place("Office", "", 48.85, 2.35)
    svc.add_watch(
        place["id"], kind, clock_at(BASE + 2 * HOUR), clock_at(BASE + 4 * HOUR), "0123456"
    )
    assert len([a for a in alerts(svc) if a["subject"].startswith("watch")]) == count
    svc.remove_watch(svc.state()["watches"][0]["id"])
    assert not [a for a in alerts(svc) if a["subject"].startswith("watch")]


async def test_a_trip_is_checked_along_its_road_at_its_departure_time(svc, web):
    web.rain = dict.fromkeys(ALL, WET)
    trip = await svc.save_trip(None, TRIP | {"depart": clock_at(NOW + HOUR)})
    assert trip["timezone"] == "Europe/Paris"
    (a,) = alerts(svc)
    assert a["subject"] == f"trip:{trip['id']}" and a["label"] == "Commute"
    assert a["headline"]["starts_at"] >= NOW + HOUR - 60
    svc.remove_trip(trip["id"])
    assert alerts(svc) == []


async def test_a_trip_more_than_a_day_away_costs_no_lookups(svc, web):
    later = (datetime.fromtimestamp(NOW, ZoneInfo("Europe/Paris")).weekday() + 3) % 7
    await svc.save_trip(None, TRIP | {"depart": clock_at(NOW + HOUR), "days": str(later)})
    assert web.count("router.project-osrm.org") == 0 and alerts(svc) == []


async def test_the_test_alert_removes_itself(svc, clock):
    svc.watcher.test()
    assert alerts(svc)[0]["subject"] == "test"
    clock.now += 601
    assert alerts(svc) == []
