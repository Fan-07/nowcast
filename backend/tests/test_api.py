import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from helpers import NOW, cfg, flat, ramp
from nowcast.config import Settings
from nowcast.main import create_app
from nowcast.providers import geocode
from nowcast.service import NowcastService
from nowcast.store import Store

BERLIN = {"name": "Berlin", "country": "Germany", "latitude": 52.52, "longitude": 13.405}


class FakeAggregator:
    def __init__(self):
        self.status = {"open_meteo": {"ok": True, "error": None, "at": NOW}}
        self.calls = 0

    def seed(self, series):
        pass

    async def refresh(self, spots, now):
        self.calls += 1
        out = {}
        for s in spots:
            calm, drop = flat("GFS"), ramp("ICON", "surface_pressure", {0: 1010.0, 2: 1007.0})
            for x in (calm, drop):
                x.spot_id = s.id
            out[s.id] = [calm, drop]
        return out


@pytest.fixture
def setup(tmp_path):
    settings = Settings(ollama_models=[], db_path=tmp_path / "n.db")
    service = NowcastService(
        settings, Store(settings.db_path), cfg(), aggregator=FakeAggregator(), clock=lambda: NOW
    )
    with TestClient(create_app(service, poll=False)) as client:
        yield client, service


def test_spot_without_data(setup):
    client, _ = setup
    assert client.get("/api/city").json() == {"city": None, "spots": []}
    assert client.post("/api/spots", json={"latitude": 1, "longitude": 2}).status_code == 409
    body = client.put("/api/city", json=BERLIN).json()
    assert [s["name"] for s in body["spots"]] == ["Center", "North", "South", "East", "West"]
    rows = client.get("/api/overview").json()["spots"]
    assert len(rows) == 5 and not any(r["has_data"] for r in rows)


async def test_refresh_analyses_every_spot_and_records_events(setup):
    client, service = setup
    client.put("/api/city", json=BERLIN)
    pin = client.post(
        "/api/spots", json={"name": "Office", "latitude": 52.5, "longitude": 13.4}
    ).json()
    await service.refresh()
    rows = client.get("/api/overview").json()["spots"]
    assert len(rows) == 6 and all(r["has_data"] for r in rows)
    first = rows[0]
    assert first["assessment"]["risk_level"] == "watch"
    assert first["assessment"]["method"] == "rules"
    assert first["active_events"] == 1
    assert first["shifts"][0]["signal"] == "pressure"
    assert [h["level"] for h in first["hourly_risk"]] == ["clear"] * 4

    detail = client.get(f"/api/spots/{pin['id']}").json()
    assert detail["spot"]["kind"] == "pin" and len(detail["series"]) == 2
    assert detail["analysis"]["shifts"][0]["models_agree"][0]["label"] == "ICON"
    (event,) = detail["events"]
    assert event["type"] == "ShiftDetected" and event["id"] and event["status"] == "active"
    assert len(client.get("/api/events?status=active").json()) == 6

    await service.refresh()  # same shift again: updated, not duplicated
    assert len(client.get("/api/events").json()) == 6


def test_switching_city_and_deleting_pins(setup):
    client, _ = setup
    client.put("/api/city", json=BERLIN)
    pin = client.post("/api/spots", json={"latitude": 52.5, "longitude": 13.4}).json()
    assert pin["name"] == "Pin 1"
    client.put("/api/city", json={"name": "Paris", "latitude": 48.85, "longitude": 2.35})
    assert client.get("/api/city").json()["city"]["name"] == "Paris"
    assert [c["name"] for c in client.get("/api/cities").json()] == ["Berlin", "Paris"]
    assert client.delete(f"/api/spots/{pin['id']}").status_code == 204
    assert client.delete(f"/api/spots/{pin['id']}").status_code == 404
    assert client.get("/api/spots/9999").status_code == 404


def test_rejects_bad_coordinates(setup):
    client, _ = setup
    assert client.put("/api/city", json={**BERLIN, "latitude": 95}).status_code == 422


def test_status_and_page(setup):
    client, _ = setup
    s = client.get("/api/status").json()
    assert s["sources"]["open_meteo"]["ok"] and s["models"]["enabled"] is False
    page = client.get("/")
    assert "<title>Nowcast</title>" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert client.get("/js/main.js").headers["cache-control"] == "no-cache"


@respx.mock
def test_city_search(setup):
    client, _ = setup
    respx.get(geocode.URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "name": "Berlin",
                        "country": "Germany",
                        "admin1": "Land Berlin",
                        "latitude": 52.52,
                        "longitude": 13.41,
                    }
                ]
            },
        )
    )
    (hit,) = client.get("/api/cities/search?q=berl").json()
    assert hit["admin1"] == "Land Berlin"
    assert client.get("/api/cities/search?q=b").json() == []


@respx.mock
def test_city_search_down(setup):
    client, _ = setup
    respx.get(geocode.URL).mock(side_effect=httpx.ConnectError("x"))
    assert client.get("/api/cities/search?q=berlin").status_code == 502
