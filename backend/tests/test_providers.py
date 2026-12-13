import httpx
import pytest
import respx
from helpers import NOW, spot
from nowcast.aggregator import Aggregator, build_providers
from nowcast.config import Settings
from nowcast.providers import open_meteo, openweathermap, weatherapi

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
    far = dict(hour, time_epoch=T0 + 30 * 3600)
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
    assert [p.name for p in build_providers(Settings())] == ["open_meteo"]
    both = Settings(weatherapi_key="a", openweathermap_key="b")
    assert [p.name for p in build_providers(both)] == ["open_meteo", "weatherapi", "openweathermap"]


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
