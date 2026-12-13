import httpx
import pytest
from fakes import FakeWeb
from helpers import BASE, HOUR, NOW
from nowcast.errors import NoRoute
from nowcast.providers.base import SourceError
from nowcast.providers.google import GoogleMaps, GoogleWeather
from nowcast.providers.open_maps import OpenMaps
from nowcast.schema import Spot

SPOTS = [Spot(id=7, latitude=48.85, longitude=2.35)]
OPEN = ("https://photon.komoot.io", "https://router.project-osrm.org")


async def weather(web):
    async with httpx.AsyncClient() as client:
        (s,) = await GoogleWeather("g-key").fetch(client, SPOTS, NOW)
    return s


async def test_weather_is_lined_up_with_our_hours(web):
    s = await weather(web)
    at = {r.valid_at: r for r in s.hourly}
    assert at[BASE + 3 * HOUR].precipitation == 6 and at[BASE + 3 * HOUR].weather_code == 65
    assert at[BASE + 2 * HOUR].precipitation == 0 and at[BASE].temperature_2m == 21
    assert s.current.relative_humidity_2m == 51 and s.current.visibility == 16000
    assert s.spot_id == 7 and s.label == "Google"


async def test_minute_rain_is_added_up_into_quarters(web):
    s = await weather(web)
    assert s.minutely_15[0].precipitation == 0
    wet = next(r for r in s.minutely_15 if r.precipitation >= 0.1)
    assert wet.valid_at == NOW + 1800 - 600 + 900 and wet.precipitation_probability == 80


async def test_the_hourly_forecast_stands_where_minutes_are_not_offered(web: FakeWeb):
    web.fail = {"minutes"}
    s = await weather(web)
    assert s.minutely_15 == [] and s.hourly


async def test_a_refused_key_is_an_ordinary_failure(web: FakeWeb):
    web.fail = {"google"}
    with pytest.raises(SourceError, match="403"):
        await weather(web)


async def test_search_then_look_up_the_chosen_place(web):
    async with httpx.AsyncClient() as client:
        maps = GoogleMaps("g-key", client)
        found = await maps.search("louv", (48.8, 2.3), "session")
        place = await maps.resolve(found[0]["ref"], "session")
    assert found == [{"ref": "ChIJ_1", "name": "Louvre Museum", "detail": "Paris, France"}]
    assert place == {"name": "Louvre Museum", "lat": 48.8606, "lon": 2.3376}


async def test_naming_a_point_skips_plus_codes(web):
    async with httpx.AsyncClient() as client:
        found = await GoogleMaps("g-key", client).reverse(48.85, 2.35)
    assert found == {"name": "10 Rue de Rivoli", "detail": "75004 Paris, France", "area": "Paris"}


async def test_google_steps_are_stretched_to_include_traffic(web):
    async with httpx.AsyncClient() as client:
        (leg,) = (
            await GoogleMaps("g-key", client).route(
                [{"lat": 48.85, "lon": 2.35}, {"lat": 48.9, "lon": 2.45}]
            )
        ).legs
    assert [s.seconds for s in leg] == [480, 720]
    assert leg[0].points == [(48.85, 2.35), (48.9, 2.35)] and leg[1].maneuver == "turn_right"


async def test_open_search_and_naming(web):
    async with httpx.AsyncClient() as client:
        maps = OpenMaps(*OPEN, client)
        found = await maps.search("louvre", None, "")
        named = await maps.reverse(48.8, 2.3)
    assert found == [
        {"name": "Louvre", "detail": "Rue de Rivoli, Paris, France", "lat": 48.8606, "lon": 2.3376}
    ]
    assert named["name"] == "Louvre"


async def test_open_route_has_readable_directions(web):
    async with httpx.AsyncClient() as client:
        (leg,) = (
            await OpenMaps(*OPEN, client).route(
                [{"lat": 48.85, "lon": 2.35}, {"lat": 48.95, "lon": 2.35}]
            )
        ).legs
    assert [s.instruction for s in leg] == ["Turn left onto Main Road", "Arrive"]


async def test_no_road_is_its_own_answer(web: FakeWeb):
    web.roads = False
    async with httpx.AsyncClient() as client:
        with pytest.raises(NoRoute):
            await OpenMaps(*OPEN, client).route([{"lat": 0, "lon": 0}, {"lat": 1, "lon": 1}])
