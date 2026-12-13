import pytest
from fakes import WET
from helpers import BASE, HOUR, NOW
from nowcast.errors import NoRoute, NotFound, PlaceLimit

ALL = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]
TWO_STOPS = [
    {"name": "Home", "lat": 48.85, "lon": 2.35},
    {"name": "Work", "lat": 49.2, "lon": 2.35},
]


async def test_a_saved_place_gets_its_weather_and_time_zone(svc):
    place = await svc.add_place("Home", "home", 48.85, 2.35)
    assert place["timezone"] == "Europe/Paris" and place["role"] == "home"
    (row,) = svc.state()["places"]
    assert row["hours"][0]["at"] == BASE and row["hours"][0]["condition"] == "clear"
    assert len(row["hours"]) == 24 and row["headline"] is None


async def test_rain_on_the_way_is_the_headline(svc, web):
    web.rain = dict.fromkeys(ALL, WET)
    await svc.add_place("Home", "home", 48.85, 2.35)
    h = svc.state()["places"][0]["headline"]
    assert (h["kind"], h["phase"], h["starts_at"]) == ("heavy_rain", "starting", BASE + HOUR)


async def test_saving_the_same_spot_twice_updates_it(svc):
    a = await svc.add_place("Home", "", 48.85, 2.35)
    b = await svc.add_place("My flat", "home", 48.8501, 2.3501)
    assert a["id"] == b["id"] and b["name"] == "My flat" and len(svc.store.places()) == 1


async def test_only_one_place_holds_a_role(svc):
    a = await svc.add_place("Home", "home", 48.85, 2.35)
    await svc.add_place("New home", "home", 48.9, 2.4)
    assert svc.store.place(a["id"])["role"] == ""


async def test_there_is_a_limit_on_saved_places(make_service):
    svc = make_service(max_places=1)
    await svc.add_place("Home", "", 48.85, 2.35)
    with pytest.raises(PlaceLimit):
        await svc.add_place("Work", "", 48.95, 2.45)


async def test_here_follows_the_device_but_ignores_small_moves(svc, web):
    first = await svc.locate(48.85, 2.35)
    calls = len(web.calls)
    assert (await svc.locate(48.851, 2.351))["id"] == first["id"] and len(web.calls) == calls
    moved = await svc.locate(48.95, 2.35)
    assert moved["id"] == first["id"] and moved["lat"] == 48.95
    assert [p["role"] for p in svc.store.places()] == ["here"]


async def test_removing_a_place_forgets_it_everywhere(svc):
    p = await svc.add_place("Home", "", 48.85, 2.35)
    svc.add_watch(p["id"], "rain", "08:00", "09:00", "0123456")
    svc.remove_place(p["id"])
    assert svc.state()["places"] == [] and svc.store.watches() == []
    with pytest.raises(NotFound):
        svc.remove_place(p["id"])


async def test_a_point_nobody_saved_has_a_forecast(svc):
    found = await svc.forecast(48.85, 2.35)
    assert found["timezone"] == "Europe/Paris" and found["hours"][0]["at"] == BASE


async def test_a_route_carries_the_road_its_samples_and_departures(svc, web):
    web.rain = dict.fromkeys(ALL, WET)
    r = await svc.route(TWO_STOPS)
    assert r["stops"][0] == 0 and r["stops"][-1] == len(r["points"]) - 1
    assert r["samples"][0] == 0 and r["samples"][-1] == len(r["points"]) - 1
    first, later = r["departures"][0], r["departures"][2]
    assert first["at"] == NOW and first["condition"] == "clear"  # arrives before the rain
    assert later["at"] == BASE + HOUR and later["condition"] == "heavy_rain"
    assert later["chance"] == 80 and later["headline"]["severity"] == 2
    assert first["samples"][0]["badge"] and first["samples"][-1]["badge"]
    assert r["steps"][0]["instruction"] == "Turn left onto Main Road"


async def test_a_road_is_asked_for_once_then_kept(svc, web):
    await svc.route(TWO_STOPS)
    await svc.route(TWO_STOPS)
    assert web.count("router.project-osrm.org") == 1


async def test_departures_can_start_later_in_the_day(svc):
    r = await svc.route(TWO_STOPS, around=NOW + 5 * HOUR)
    assert r["departures"][0]["at"] == NOW + 3 * HOUR - 600


async def test_no_road_is_reported(svc, web):
    web.roads = False
    with pytest.raises(NoRoute):
        await svc.route(TWO_STOPS)


async def test_polling_only_refreshes_when_due(svc, clock):
    await svc.add_place("Home", "", 48.85, 2.35)
    assert await svc.poll_once()
    assert not await svc.poll_once()
    clock.now += 11 * 60
    assert await svc.poll_once()


async def test_weather_survives_a_restart(svc, make_service):
    await svc.add_place("Home", "", 48.85, 2.35)
    svc.store.close()
    again = make_service()
    assert again.state()["places"][0]["hours"]
