"""Ways of travelling, traffic, and the movement plan being followed."""

import httpx
import pytest
from fakes import WET
from helpers import NOW
from nowcast.errors import NoRoute, NotFound
from nowcast.providers.google import GoogleMaps
from nowcast.routing.plan import Plans
from nowcast.store import Store

ALL = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]
STOPS = [
    {"name": "Home", "lat": 48.85, "lon": 2.35},
    {"name": "Shop", "lat": 48.9, "lon": 2.35},
    {"name": "Work", "lat": 48.95, "lon": 2.35},
]


async def test_google_asks_for_traffic_only_by_car(web):
    async with httpx.AsyncClient() as client:
        maps = GoogleMaps("g-key", client)
        car = await maps.route(STOPS[:2], "drive")
        walk = await maps.route(STOPS[:2], "walk")
        with pytest.raises(NoRoute):
            await maps.route(STOPS[:2], "bicycle")
    drive, foot, bike = web.route_asks
    assert drive["routingPreference"] == "TRAFFIC_AWARE_OPTIMAL"
    assert drive["extraComputations"] == ["TRAFFIC_ON_POLYLINE"]
    assert foot["travelMode"] == "WALK" and "routingPreference" not in foot
    assert bike["travelMode"] == "BICYCLE"
    assert [(t.speed, t.points) for t in car.traffic] == [("jam", [(48.9, 2.35), (48.9, 2.45)])]
    assert car.delay == 240 and car.warnings == ["This route has tolls."]
    assert walk.traffic == [] and walk.delay == 0


async def test_three_ways_side_by_side(svc, web):
    modes = {m["mode"]: m for m in await svc.modes(STOPS)}
    assert list(modes) == ["drive", "bicycle", "walk"]
    car, bike, foot = modes["drive"], modes["bicycle"], modes["walk"]
    assert car["metres"] == bike["metres"] == foot["metres"]
    assert car["seconds"] < bike["seconds"] < foot["seconds"]
    assert car["condition"] == "clear" and car["points"][0] == [48.85, 2.35]
    assert web.count("routing.openstreetmap.de") == 2


async def test_a_way_that_cannot_be_found_says_so_and_the_rest_still_come(svc, web):
    web.fail.add("bicycle")
    modes = {m["mode"]: m for m in await svc.modes(STOPS)}
    assert modes["bicycle"] == {"mode": "bicycle", "error": "No way found"}
    assert modes["walk"]["seconds"] > 0


async def test_a_route_by_bike_is_kept_apart_from_the_one_by_car(svc, web):
    car = await svc.route(STOPS, mode="drive")
    bike = await svc.route(STOPS, mode="bicycle")
    assert car["mode"] == "drive" and bike["mode"] == "bicycle"
    assert bike["seconds"][-1] > car["seconds"][-1]
    assert car["traffic"] == [] and car["delay"] == 0


async def test_a_trip_remembers_how_you_travel(svc):
    trip = await svc.save_trip(None, {"name": "Ride", "stops": STOPS, "depart": "08:00",
                                      "days": "0123456", "mode": "bicycle"})  # fmt: skip
    assert trip["mode"] == "bicycle"
    assert svc.state()["trips"][0]["mode"] == "bicycle"


async def test_a_plan_shows_the_weather_at_each_stop_and_warns_on_the_way(svc, web):
    web.rain = dict.fromkeys(ALL, WET)
    plan = await svc.start_plan("Errands", STOPS, "drive")
    assert plan["name"] == "Errands" and plan["started_at"] == NOW
    at = plan["at_stops"]
    assert len(at) == 3 and at[0]["at"] == NOW and at[0]["at"] < at[1]["at"] < at[2]["at"]
    assert {"condition", "temperature", "is_day"} <= set(at[0])
    assert svc.state()["plan"]["name"] == "Errands"


async def test_removing_stops_reroutes_and_the_last_removal_ends_the_plan(svc):
    await svc.start_plan("Errands", STOPS, "walk")
    plan = await svc.change_plan([STOPS[0], STOPS[2]])
    assert [s["name"] for s in plan["stops"]] == ["Home", "Work"] and len(plan["at_stops"]) == 2
    assert await svc.change_plan([STOPS[0]]) is None
    assert svc.state()["plan"] is None
    with pytest.raises(NotFound):
        await svc.change_plan(STOPS)


async def test_ending_a_plan_clears_its_alert_and_keeps_trips_and_places(svc, web):
    web.rain = dict.fromkeys(ALL, WET)
    await svc.add_place("Home", "home", 48.85, 2.35)
    await svc.save_trip(
        None, {"name": "Ride", "stops": STOPS, "depart": "08:00", "days": "0123456"}
    )
    svc.clock = lambda: NOW + 3 * 3600  # rain is under way by now
    await svc.start_plan("Errands", STOPS, "drive")
    assert any(a["subject"] == "plan" for a in svc.state()["alerts"])
    svc.end_plan()
    state = svc.state()
    assert state["plan"] is None and not any(a["subject"] == "plan" for a in state["alerts"])
    assert len(state["places"]) == 1 and len(state["trips"]) == 1


def test_a_plan_outlives_a_restart(tmp_path):
    store = Store(tmp_path / "n.db")
    Plans(store).start("Errands", STOPS, "walk", NOW)
    store.close()
    again = Store(tmp_path / "n.db")
    assert Plans(again).get()["stops"] == STOPS
    again.close()


def test_trips_saved_before_ways_of_travelling_go_by_car(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.executescript(
            "CREATE TABLE trips (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
            " stops TEXT NOT NULL, depart TEXT NOT NULL, days TEXT NOT NULL, timezone TEXT NOT NULL);"
            "INSERT INTO trips (name, stops, depart, days, timezone)"
            " VALUES ('Old', '[]', '08:00', '0', 'UTC'); PRAGMA user_version = 2;"
        )
    db.close()
    store = Store(path)
    assert store.trips()[0]["mode"] == "drive"
    store.close()
