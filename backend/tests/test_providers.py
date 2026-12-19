import httpx
import pytest
import respx
from helpers import NOW, spot
from nowcast.aggregator import Aggregator, build_providers
from nowcast.config import Settings
from nowcast.providers import met_norway, open_meteo, openweathermap, weatherapi

T0 = NOW - NOW % 3600
MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]


def om_place(models=MODELS, minutely=True, drop=()):
    times = [T0 + h * 3600 for h in range(-3, 7)]
    hourly = {"time": times}
    for m in models:
        if m in drop:
            continue
        for f in open_meteo.HOURLY:
            hourly[f"{f}_{m}"] = [1 if f == "weather_code" else 1.5] * len(times)
        hourly[f"surface_pressure_{m}"] = [1000.0 + i for i in range(len(times))]
    place = {"hourly": hourly}
    if minutely:
        mt = [T0 + i * 900 for i in range(-4, 24)]
        place["minutely_15"] = {"time": mt} | {
            f"temperature_2m_{m}": [float(i) for i in range(len(mt))] for m in models
        }
    return place


def test_open_meteo_one_series_per_model_and_spot():
    spots = [spot(1), spot(2, "North")]
    out = open_meteo.parse([om_place(), om_place()], spots, MODELS, NOW)
    assert [(s.spot_id, s.label) for s in out] == [
        (1, "ECMWF"),
        (1, "GFS"),
        (1, "ICON"),
        (2, "ECMWF"),
        (2, "GFS"),
        (2, "ICON"),
    ]
    s = out[0]
    assert s.key == "open_meteo:ecmwf_ifs025"
    assert len(s.hourly) == 10 and s.hourly[0].surface_pressure == 1000.0
    assert s.hourly[0].weather_code == 1 and isinstance(s.hourly[0].weather_code, int)
    assert len(s.minutely_15) == 28
    # "now" is the latest 15-minute row at or before now (10 past -> the :00 row)
    assert s.current.valid_at == T0


def test_open_meteo_skips_a_model_with_no_data_and_works_without_minutely():
    out = open_meteo.parse(
        [om_place(minutely=False, drop=("gfs_seamless",))], [spot()], MODELS, NOW
    )
    assert [s.label for s in out] == ["ECMWF", "ICON"]
    assert out[0].minutely_15 == [] and out[0].current.valid_at == T0


def test_open_meteo_single_model_has_no_suffix():
    place = {"hourly": {"time": [T0], "temperature_2m": [3.0], "cape": [100]}}
    (s,) = open_meteo.parse(place, [spot()], ["icon_seamless"], NOW)
    assert s.hourly[0].temperature_2m == 3.0 and s.hourly[0].cape == 100


def test_weatherapi_maps_fields():
    hour = {
        "time_epoch": T0 + 3600,
        "temp_c": 12.1,
        "precip_mm": 2.5,
        "chance_of_rain": 80,
        "pressure_mb": 1004,
        "wind_kph": 20,
        "gust_kph": 41.4,
        "vis_km": 6,
        "condition": {"code": 1243},
    }
    far = dict(hour, time_epoch=T0 + 40 * 3600)
    payload = {
        "current": dict(hour, last_updated_epoch=T0),
        "forecast": {"forecastday": [{"hour": [hour, far]}]},
    }
    s = weatherapi.parse(payload, spot(), NOW)
    (r,) = s.hourly
    assert (r.precipitation, r.precipitation_probability, r.pressure_msl) == (2.5, 80, 1004)
    assert r.pressure == 1004 and r.surface_pressure is None
    assert (r.wind_gusts_10m, r.visibility, r.weather_code) == (41.4, 6000, 81)
    assert s.label == "WeatherAPI" and s.current.valid_at == T0


def test_openweathermap_converts_units_and_steps():
    row = {
        "dt": T0 + 3600,
        "main": {"temp": 9, "pressure": 1009, "sea_level": 1009, "grnd_level": 1001},
        "wind": {"speed": 5, "gust": 10},
        "rain": {"3h": 3.0},
        "pop": 0.62,
        "visibility": 8000,
        "weather": [{"id": 521}],
    }
    s = openweathermap.parse({"dt": T0, "main": {"temp": 8}}, {"list": [row]}, spot(), NOW)
    (r,) = s.hourly
    assert s.step_minutes == 180
    assert (r.precipitation, r.precipitation_probability) == (1.0, 62)
    assert (r.wind_speed_10m, r.wind_gusts_10m) == (18.0, 36.0)
    assert (r.surface_pressure, r.weather_code) == (1001, 81)
    assert s.current.precipitation == 0.0  # no rain block means dry


def test_secondary_sources_only_with_keys():
    assert [p.name for p in build_providers(Settings())] == ["open_meteo", "met_norway"]
    both = Settings(weatherapi_key="a", openweathermap_key="b")
    assert [p.name for p in build_providers(both)] == [
        "open_meteo",
        "met_norway",
        "weatherapi",
        "openweathermap",
    ]


@respx.mock
async def test_open_meteo_request():
    route = respx.get(open_meteo.URL).mock(return_value=httpx.Response(200, json=[om_place()]))
    async with httpx.AsyncClient() as client:
        out = await open_meteo.OpenMeteo(MODELS).fetch(client, [spot()], NOW)
    params = route.calls[0].request.url.params
    assert params["models"] == ",".join(MODELS) and "cape" in params["hourly"]
    assert params["timeformat"] == "unixtime"
    assert len(out) == 3


class Flaky:
    name = "flaky"

    def __init__(self):
        self.fail = False

    async def fetch(self, client, spots, now):
        if self.fail:
            raise httpx.ConnectError("down")
        return [open_meteo.parse(om_place(), [s], ["icon_seamless"], now)[0] for s in spots]


async def test_keeps_last_good_for_three_hours():
    flaky = Flaky()
    agg = Aggregator([flaky], max_age_hours=3, client=httpx.AsyncClient())
    first = await agg.refresh([spot()], NOW)
    assert len(first[1]) == 1 and agg.status["flaky"]["ok"]
    flaky.fail = True
    later = await agg.refresh([spot()], NOW + 2 * 3600)
    assert later[1][0].fetched_at == NOW
    assert agg.status["flaky"] == {"ok": False, "error": "ConnectError: down", "at": NOW + 7200}
    assert (await agg.refresh([spot()], NOW + 4 * 3600))[1] == []


async def test_one_failing_source_does_not_stop_others():
    good, bad = Flaky(), Flaky()
    bad.name, bad.fail = "bad", True
    agg = Aggregator([good, bad], client=httpx.AsyncClient())
    out = await agg.refresh([spot(1), spot(2)], NOW)
    assert len(out[1]) == 1 and len(out[2]) == 1


@pytest.mark.parametrize("owm_id,code", [(211, 95), (301, 53), (800, 0), (741, 45), (None, None)])
def test_owm_codes(owm_id, code):
    assert openweathermap.wmo(owm_id) == code


# --- MET Norway ------------------------------------------------------------------------------


def _iso(t: int) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def met_payload(hours=range(-4, 8), six_hourly=()):
    rows = []
    for h in hours:
        t = T0 + h * 3600
        rows.append(
            {
                "time": _iso(t),
                "data": {
                    "instant": {
                        "details": {
                            "air_temperature": 10.0 + h,
                            "air_pressure_at_sea_level": 1010.0,
                            "wind_speed": 5.0,
                            "cloud_area_fraction": 80.0,
                            "relative_humidity": 70.0,
                        }
                    },
                    "next_1_hours": {
                        "summary": {"symbol_code": "heavyrain" if h == 1 else "cloudy_day"},
                        "details": {"precipitation_amount": 4.0 if h == 1 else 0.0},
                    },
                },
            }
        )
    for h in six_hourly:
        rows.append(
            {
                "time": _iso(T0 + h * 3600),
                "data": {
                    "instant": {"details": {"air_temperature": -2.0}},
                    "next_6_hours": {
                        "summary": {"symbol_code": "snow"},
                        "details": {"precipitation_amount": 3.0, "air_temperature_min": -5.0},
                    },
                },
            }
        )
    return {"properties": {"timeseries": rows}}


def test_met_norway_rain_belongs_to_the_hour_it_ends():
    s = met_norway.parse(met_payload(), spot(), NOW)
    assert s.key == "met_norway:forecast" and s.label == "MET Norway"
    by_time = {r.valid_at: r for r in s.hourly}
    assert by_time[T0 + 2 * 3600].precipitation == 4.0  # the 01:00-02:00 hour
    assert by_time[T0 + 2 * 3600].weather_code == 65
    assert by_time[T0 + 3600].precipitation == 0.0
    r = by_time[T0]
    assert r.wind_speed_10m == 18.0 and r.pressure_msl == 1010.0 and r.is_day == 1.0
    assert s.current.valid_at == T0
    assert min(by_time) == T0 - 2 * 3600  # nothing older than three hours before now


def test_met_norway_codes():
    assert met_norway.code_for("lightrainshowers_night") == 80
    assert met_norway.code_for("heavyrainandthunder") == 95
    assert met_norway.code_for("clearsky_day") == 0
    assert met_norway.code_for(None) is None


def test_met_norway_days_add_up_rain_and_extremes():
    rows = met_norway.days(met_payload(six_hourly=[30, 36]), "UTC", NOW)
    assert rows[0]["high"] >= 10.0 and rows[0]["chance"] is None
    total = sum(r["rain"] for r in rows)
    assert total == 4.0 + 3.0 + 3.0
    assert min(r["low"] for r in rows) == -5.0
    assert any(r["code"] == 73 for r in rows)


@respx.mock
async def test_met_norway_request_names_the_app_and_keeps_four_decimals():
    route = respx.get(met_norway.URL).mock(return_value=httpx.Response(200, json=met_payload()))
    async with httpx.AsyncClient() as client:
        out = await met_norway.MetNorway().fetch(client, [spot()], NOW)
    request = route.calls[0].request
    assert request.headers["user-agent"].startswith("nowcast/")
    assert request.url.params["lat"] == "52.5000"
    assert len(out) == 1


@respx.mock
async def test_open_meteo_rests_after_its_daily_limit():
    route = respx.get(open_meteo.URL).mock(return_value=httpx.Response(429, json={}))
    source = open_meteo.OpenMeteo(MODELS)
    async with httpx.AsyncClient() as client:
        with pytest.raises(httpx.HTTPStatusError):
            await source.fetch(client, [spot()], NOW)
        with pytest.raises(Exception, match="resting"):
            await source.fetch(client, [spot()], NOW + 600)
    assert route.call_count == 2  # the two requests of the first try; none while resting


@respx.mock
async def test_open_meteo_asks_each_model_only_what_is_compared_and_details_once():
    def answer(request):
        q = request.url.params
        if "models" in q:
            assert q["hourly"].split(",") == open_meteo.CORE and "minutely_15" not in q
            place = om_place(minutely=False)  # as the real one: only what was asked
            place["hourly"] = {
                k: v
                for k, v in place["hourly"].items()
                if not k.startswith(tuple(open_meteo.DETAIL))
            }
            return httpx.Response(200, json=place)
        assert q["hourly"].split(",") == open_meteo.DETAIL and "minutely_15" in q
        times = [T0 - 3600, T0, T0 + 3600]
        return httpx.Response(200, json={"hourly": {"time": times, "uv_index": [1, 2, 3]}})

    respx.get(open_meteo.URL).mock(side_effect=answer)
    async with httpx.AsyncClient() as client:
        out = await open_meteo.OpenMeteo(MODELS).fetch(client, [spot()], NOW)
    first, *others = out
    assert any(r.uv_index is not None for r in first.hourly)
    assert all(r.uv_index is None for s in others for r in s.hourly)
    assert len(out) == len(MODELS)


@respx.mock
async def test_open_meteo_still_answers_when_the_details_fail():
    def answer(request):
        if "models" in request.url.params:
            return httpx.Response(200, json=om_place())
        return httpx.Response(500, json={})

    respx.get(open_meteo.URL).mock(side_effect=answer)
    async with httpx.AsyncClient() as client:
        out = await open_meteo.OpenMeteo(MODELS).fetch(client, [spot()], NOW)
    assert len(out) == len(MODELS) and all(s.hourly for s in out)


# --- rough position from the connection ------------------------------------------------------


@respx.mock
async def test_rough_position_asks_about_our_own_address_for_local_pages():
    from nowcast.providers import ip_location

    route = respx.get("https://ipwho.is/").mock(
        return_value=httpx.Response(
            200, json={"success": True, "latitude": 27.7, "longitude": 85.3}
        )
    )
    async with httpx.AsyncClient() as client:
        found = await ip_location.locate_ip(client, "127.0.0.1")
    assert found == {"lat": 27.7, "lon": 85.3, "accuracy": ip_location.ROUGH_METRES}
    assert route.called


@respx.mock
async def test_rough_position_tries_the_next_service():
    from nowcast.providers import ip_location

    respx.get("https://ipwho.is/8.8.8.8").mock(return_value=httpx.Response(429, json={}))
    respx.get("https://ipapi.co/8.8.8.8/json/").mock(
        return_value=httpx.Response(200, json={"latitude": 1.5, "longitude": 2.5})
    )
    async with httpx.AsyncClient() as client:
        found = await ip_location.locate_ip(client, "8.8.8.8")
    assert (found["lat"], found["lon"]) == (1.5, 2.5)


@respx.mock
async def test_rough_position_fails_when_nobody_knows():
    from nowcast.providers import ip_location
    from nowcast.providers.base import SourceError

    respx.get("https://ipwho.is/").mock(return_value=httpx.Response(200, json={"success": False}))
    respx.get("https://ipapi.co/json/").mock(return_value=httpx.Response(200, json={"error": True}))
    async with httpx.AsyncClient() as client:
        with pytest.raises(SourceError):
            await ip_location.locate_ip(client, "10.0.0.5")


@respx.mock
async def test_rough_position_falls_back_to_the_time_zone():
    from nowcast.providers import ip_location

    respx.get("https://ipwho.is/").mock(return_value=httpx.Response(403, text="no"))
    respx.get("https://ipapi.co/json/").mock(return_value=httpx.Response(429, json={}))
    async with httpx.AsyncClient() as client:
        found = await ip_location.locate_ip(client, "10.0.0.5", "Asia/Katmandu")
    assert found["name"] == "Katmandu"
    assert abs(found["lat"] - 27.7) < 0.1 and abs(found["lon"] - 85.3) < 0.1
    assert found["accuracy"] == ip_location.ZONE_METRES
    assert ip_location.locate_zone("Not/AZone") is None


@respx.mock
async def test_search_uses_town_names_when_photon_turns_us_away():
    from nowcast.providers.open_maps import GEOCODE, OpenMaps

    respx.get("https://photon.test/api").mock(return_value=httpx.Response(403, text="no"))
    respx.get(GEOCODE).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "name": "Pokhara",
                        "latitude": 28.2,
                        "longitude": 83.98,
                        "admin1": "Gandaki",
                        "country": "Nepal",
                    },
                ]
            },
        )
    )
    async with httpx.AsyncClient() as client:
        found = await OpenMaps("https://photon.test", "https://osrm.test", client).search(
            "pokhara", None, ""
        )
    assert found == [{"name": "Pokhara", "detail": "Gandaki, Nepal", "lat": 28.2, "lon": 83.98}]


@respx.mock
async def test_naming_a_spot_uses_nominatim_when_photon_turns_us_away():
    from nowcast.providers.open_maps import NOMINATIM, OpenMaps

    respx.get("https://photon.test/reverse").mock(return_value=httpx.Response(403, text="no"))
    respx.get(NOMINATIM).mock(
        return_value=httpx.Response(
            200,
            json={
                "name": "Thamel",
                "address": {"suburb": "Thamel", "city": "Kathmandu", "country": "Nepal"},
            },
        )
    )
    async with httpx.AsyncClient() as client:
        found = await OpenMaps("https://photon.test", "https://osrm.test", client).reverse(
            27.7, 85.3
        )
    assert found == {"name": "Thamel", "detail": "Kathmandu, Nepal", "area": "Kathmandu"}


@respx.mock
async def test_newest_release_is_found_and_kept_for_an_hour():
    from nowcast.providers import releases

    releases._kept.clear()
    route = respx.get("https://api.github.com/repos/me/app/releases/latest").mock(
        return_value=httpx.Response(
            200,
            json={
                "tag_name": "v0.2.0",
                "html_url": "https://github.com/me/app/releases/tag/v0.2.0",
                "assets": [
                    {"name": "app.dmg", "browser_download_url": "https://x/app.dmg"},
                    {"name": "nowcast-v0.2.0.apk", "browser_download_url": "https://x/a.apk"},
                ],
            },
        )
    )
    async with httpx.AsyncClient() as client:
        first = await releases.latest(client, "me/app", now=1000)
        again = await releases.latest(client, "me/app", now=1000 + 1800)
    assert first == {
        "version": "0.2.0",
        "url": "https://github.com/me/app/releases/tag/v0.2.0",
        "apk": "https://x/a.apk",
    }
    assert again == first and route.call_count == 1
