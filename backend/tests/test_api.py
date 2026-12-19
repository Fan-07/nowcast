import pytest
from fakes import WET
from fastapi.testclient import TestClient
from nowcast.main import create_app

ALL = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]


@pytest.fixture
def api(svc):
    with TestClient(create_app(svc, poll=False)) as client:
        yield client


def test_plan_endpoints(api):
    stops = [{"name": "A", "lat": 48.85, "lon": 2.35}, {"name": "B", "lat": 48.9, "lon": 2.35}]
    assert api.post("/api/route", json={"stops": stops, "mode": "walk"}).json()["mode"] == "walk"
    assert api.post("/api/route", json={"stops": stops, "mode": "plane"}).status_code == 422
    assert len(api.post("/api/route/modes", json={"stops": stops}).json()) == 3
    started = api.post("/api/plan", json={"name": "Go", "stops": stops, "mode": "bicycle"})
    assert started.status_code == 201 and started.json()["mode"] == "bicycle"
    assert api.get("/api/state").json()["plan"]["name"] == "Go"
    assert api.put("/api/plan", json={"stops": stops[:1]}).json() is None
    assert api.put("/api/plan", json={"stops": stops}).status_code == 404
    api.post("/api/plan", json={"name": "Go", "stops": stops})
    assert api.delete("/api/plan").status_code == 204
    assert api.get("/api/state").json()["plan"] is None


def test_config_without_a_key_uses_open_maps(api):
    assert api.get("/api/config").json() == {
        "map": "open",
        "rain_tiles": False,
        "key": "",
        "https_port": 8443,
    }


def test_config_with_a_key_sends_only_the_browser_key(make_service):
    svc = make_service(google_key="server-key", google_browser_key="browser-key")
    with TestClient(create_app(svc, poll=False)) as api:
        assert api.get("/api/config").json()["key"] == "browser-key"


def test_place_flow(api, web):
    web.rain = dict.fromkeys(ALL, WET)
    r = api.post("/api/places", json={"name": "Home", "role": "home", "lat": 48.85, "lon": 2.35})
    assert r.status_code == 201
    pid = r.json()["id"]
    state = api.get("/api/state").json()
    assert state["places"][0]["headline"]["kind"] == "heavy_rain" and len(state["alerts"]) == 1
    assert api.post(f"/api/alerts/{state['alerts'][0]['id']}/dismiss").status_code == 204
    assert api.get("/api/state").json()["alerts"] == []
    assert api.patch(f"/api/places/{pid}", json={"name": "Flat"}).json()["name"] == "Flat"
    assert api.delete(f"/api/places/{pid}").status_code == 204
    assert api.delete(f"/api/places/{pid}").json() == {"detail": "That place no longer exists."}


def test_bad_input_is_refused(api):
    assert api.post("/api/places", json={"name": " ", "lat": 1, "lon": 1}).status_code == 422
    assert api.post("/api/places", json={"name": "x", "lat": 91, "lon": 1}).status_code == 422
    bad = {"place_id": 1, "kind": "rain", "start": "08:00", "finish": "08:00"}
    assert api.post("/api/watches", json=bad).status_code == 422
    assert (
        api.post("/api/route", json={"stops": [{"name": "a", "lat": 1, "lon": 1}]}).status_code
        == 422
    )
    assert api.get("/api/search", params={"q": "a"}).status_code == 422


def test_search_reverse_forecast_and_here(api):
    assert api.get("/api/search", params={"q": "louvre"}).json()[0]["name"] == "Louvre"
    assert api.get("/api/reverse", params={"lat": 48.8, "lon": 2.3}).json()["name"] == "Louvre"
    assert len(api.get("/api/forecast", params={"lat": 48.8, "lon": 2.3}).json()["hours"]) == 24
    assert api.put("/api/here", json={"lat": 48.8, "lon": 2.3}).json()["role"] == "here"


def test_route_and_trips(api, web):
    stops = [{"name": "A", "lat": 48.85, "lon": 2.35}, {"name": "B", "lat": 49.2, "lon": 2.35}]
    assert api.post("/api/route", json={"stops": stops}).json()["departures"]
    trip = api.post(
        "/api/trips", json={"name": "Commute", "stops": stops, "depart": "08:30"}
    ).json()
    assert api.get("/api/state").json()["trips"][0]["next_departure"] > 0
    assert api.delete(f"/api/trips/{trip['id']}").status_code == 204
    web.roads = False
    island = [stops[0], {"name": "C", "lat": 40.0, "lon": -30.0}]
    r = api.post("/api/route", json={"stops": island})
    assert r.status_code == 404 and r.json()["detail"] == "No road connects these places."


def test_an_outside_failure_is_told_plainly(api, web):
    web.fail = {"open_meteo"}
    r = api.get("/api/forecast", params={"lat": 48.8, "lon": 2.3})
    assert r.status_code == 502 and "Try again" in r.json()["detail"]


def test_rain_tiles_only_with_google(api):
    assert api.get("/api/rain/3/4/2").status_code == 404


def test_the_page_and_its_files_are_served_fresh(api):
    r = api.get("/")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"


def test_lan_addresses_are_announced(monkeypatch):
    from nowcast import main
    from nowcast.config import Settings

    monkeypatch.setattr(main, "lan_address", lambda: "192.168.1.20")
    assert main.addresses(Settings(), False) == [
        "http://localhost:8000",
        "http://192.168.1.20:8000",
    ]
    assert main.addresses(Settings(), True)[1] == "https://192.168.1.20:8443"
    assert main.addresses(Settings(host="127.0.0.1"), True) == ["http://localhost:8000"]


def test_a_certificate_is_made_once_per_network_address(monkeypatch, tmp_path):
    import shutil

    from nowcast import main
    from nowcast.config import Settings

    if not shutil.which("openssl"):
        pytest.skip("openssl is not installed")
    settings = Settings(db_path=tmp_path / "nowcast.db")
    monkeypatch.setattr(main, "lan_address", lambda: "192.168.1.20")
    cert, _ = main.certificate(settings)
    made = (tmp_path / "cert.pem").stat().st_mtime_ns
    assert (
        main.certificate(settings)[0] == cert and (tmp_path / "cert.pem").stat().st_mtime_ns == made
    )
    monkeypatch.setattr(main, "lan_address", lambda: "10.0.0.5")
    main.certificate(settings)
    assert "IP:10.0.0.5" in (tmp_path / "cert-names.txt").read_text()
    assert main.certificate(Settings(https_port=0)) is None


def test_ten_days_and_air(api, web):
    here = {"lat": 48.8, "lon": 2.3}
    found = api.get("/api/days", params=here).json()
    assert found["timezone"] == "Europe/Paris" and found["air"] == 42
    # a foggy dawn is not a foggy day, and a likely storm is a storm
    assert [d["condition"] for d in found["days"]] == ["clear", "storm"]
    asked = len(web.calls)
    api.get("/api/days", params=here)
    assert len(web.calls) == asked  # kept for an hour
    web.fail.add("air")
    assert api.get("/api/days", params=here | {"lat": 50}).json()["air"] is None


def test_radar_gives_the_newest_picture_and_asks_at_most_every_five_minutes(api, web):
    frame = api.get("/api/radar").json()
    assert frame["tiles"] == "https://tiles.example/v2/radar/new/256/{z}/{x}/{y}/2/1_1.png"
    assert frame["max_zoom"] == 7 and "RainViewer" in frame["credit"]
    api.get("/api/radar")
    assert web.count("api.rainviewer.com") == 1


def test_radar_off_or_down_means_no_tiles(make_service, web):
    with TestClient(create_app(make_service(radar=False), poll=False)) as off:
        assert off.get("/api/radar").json() == {"tiles": ""}
    web.fail.add("radar")
    with TestClient(create_app(make_service(), poll=False)) as down:
        assert down.get("/api/radar").json() == {"tiles": ""}
    assert web.count("api.rainviewer.com") == 1


SUB = {
    "endpoint": "https://fcm.googleapis.com/fcm/send/abc",
    "keys": {"p256dh": "B" * 87, "auth": "A" * 22},
}


def test_push_subscriptions_come_and_go(api, svc):
    key = api.get("/api/push/key").json()["key"]
    assert len(key) == 87 and api.get("/api/push/key").json()["key"] == key  # made once, kept
    assert api.post("/api/push", json=SUB).status_code == 204
    for elsewhere in (
        "http://plain",
        "https://intranet.local/x",
        "https://fcm.googleapis.com.evil/x",
    ):
        assert api.post("/api/push", json=SUB | {"endpoint": elsewhere}).status_code == 422
    assert [s["endpoint"] for s in svc.store.push_subscriptions()] == [SUB["endpoint"]]
    assert svc.push.wanted
    assert api.post("/api/push/off", json={"endpoint": SUB["endpoint"]}).status_code == 204
    assert not svc.push.wanted


def test_the_android_app_is_vouched_for(api):
    (link,) = api.get("/.well-known/assetlinks.json").json()
    assert link["target"]["package_name"] == "io.github.fan07.nowcast"
    (print_,) = link["target"]["sha256_cert_fingerprints"]
    assert len(print_.split(":")) == 32


def test_big_answers_are_compressed_for_phones(api):
    page = api.get("/js/main.js", headers={"Accept-Encoding": "gzip"})
    assert page.headers["content-encoding"] == "gzip"
