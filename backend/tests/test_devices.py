import pytest
from fastapi.testclient import TestClient
from helpers import cfg
from nowcast.config import Settings
from nowcast.devices import COOKIE, Devices
from nowcast.main import create_app

PLACE = {"name": "Home", "lat": 48.85, "lon": 2.35}


@pytest.fixture
def hosted(tmp_path, web, clock):
    settings = Settings(db_path=tmp_path / "data" / "n.db", ollama_models=[], max_devices=2)
    devices = Devices.hosted(settings, cfg())
    made = devices.make
    devices.make = lambda key: _clocked(made(key), clock)
    with TestClient(create_app(devices, poll=False)) as client:
        yield client, tmp_path


def _clocked(service, clock):
    service.clock = clock
    return service


def switch(client, cookie: str | None) -> str | None:
    """Acts as another browser: swaps the cookie jar's device id, returns the old one."""
    old = client.cookies.get(COOKIE)
    client.cookies.clear()
    if cookie:
        client.cookies.set(COOKIE, cookie, domain="testserver.local")
    return old


def test_each_device_gets_its_own_places(hosted):
    a, folder = hosted
    assert a.post("/api/places", json=PLACE).status_code == 201
    first = switch(a, None)
    assert first and a.get("/api/state").json()["places"] == []
    assert a.cookies[COOKIE] != first
    switch(a, first)
    assert [p["name"] for p in a.get("/api/state").json()["places"]] == ["Home"]
    assert len(list((folder / "data" / "devices").glob("*.db"))) == 2


def test_a_made_up_cookie_is_replaced_and_the_server_has_a_limit(hosted):
    a, _ = hosted
    switch(a, "../../etc")
    a.get("/api/state")
    assert a.cookies[COOKIE] != "../../etc"
    switch(a, None)
    assert a.get("/api/state").status_code == 200
    switch(a, None)
    assert a.get("/api/state").status_code == 503  # max_devices=2


def test_at_home_there_is_one_device_and_no_cookie(svc):
    with TestClient(create_app(svc, poll=False)) as home:
        home.post("/api/places", json=PLACE)
        assert COOKIE not in home.cookies
        home.cookies.set(COOKIE, "y" * 22)  # ignored at home
        assert [p["name"] for p in home.get("/api/state").json()["places"]] == ["Home"]


def test_devices_come_back_after_a_restart(tmp_path, web):
    settings = Settings(db_path=tmp_path / "n.db", ollama_models=[])
    folder = tmp_path / "devices"
    folder.mkdir()
    (folder / ("x" * 22 + ".db")).touch()
    (folder / "nope.db").touch()
    assert list(Devices.hosted(settings, cfg()).services) == ["x" * 22]
