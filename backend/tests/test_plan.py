from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from helpers import BASE, HOUR, NOW, cfg
from nowcast.config import Settings
from nowcast.main import create_app
from nowcast.plan.check import SpotForecast, build_windows, judge, local_epoch
from nowcast.plan.hub import Hub
from nowcast.plan.models import PlanStop, StopInput
from nowcast.plan.service import PlanError, PlanService
from nowcast.schema import (
    CityChoice,
    Consensus,
    FinalAssessment,
    HourRisk,
    SpotAnalysis,
)
from nowcast.service import NowcastService
from nowcast.store import Store

UTC = ZoneInfo("UTC")
CITY = CityChoice(name="Testville", timezone="UTC", latitude=10.0, longitude=10.0)
# NOW is 08:10 UTC; the nowcast window runs to 12:10.


def hhmm(epoch: int) -> str:
    return f"{epoch // HOUR % 24:02d}:{epoch // 60 % 60:02d}"


def stop(stop_id, time, spot_id, stay=60, place="Center"):
    return PlanStop(
        id=stop_id,
        city_id=1,
        date="2027-01-15",
        time=time,
        label="",
        spot_id=spot_id,
        place=place,
        latitude=10,
        longitude=10,
        stay_minutes=stay,
    )


def forecast(levels: dict[int, str] | None = None, final: FinalAssessment | None = None):
    """levels: hour offset from BASE (1..4) -> level for the hour ending then."""
    levels = levels or {}
    hourly = [
        HourRisk(valid_at=BASE + h * HOUR, lead_minutes=h * 60 - 10, level=levels.get(h, "clear"))
        for h in range(1, 5)
    ]
    return SpotForecast(NOW, hourly, final)


def ensemble(level, eta):
    return FinalAssessment(
        risk_level=level,
        shift_eta_minutes=eta,
        rain_probability_adjusted=80,
        source_discrepancy_note="n",
        actionable_summary="Take cover.",
        method="ensemble",
        computed_at=NOW,
    )


# --- windows ------------------------------------------------------------------------------------


def test_local_time_uses_the_city_zone():
    assert local_epoch("2027-01-15", "08:00", UTC) == BASE
    assert local_epoch("2027-01-15", "13:30", ZoneInfo("Asia/Kolkata")) == BASE


def test_stops_and_transit_legs(tmp_path):
    store = Store(tmp_path / "n.db")
    city = store.select_city(CITY, 6)
    centre, north = store.spots(city.id)[:2]
    windows = build_windows(
        [stop(2, "11:00", north.id, 30, "North"), stop(1, "09:00", centre.id)],
        store.spots(city.id),
        UTC,
    )
    assert [(w.kind, hhmm(w.start), hhmm(w.end)) for w in windows] == [
        ("stop", "09:00", "10:00"),
        ("leg", "10:00", "11:00"),
        ("stop", "11:00", "11:30"),
    ]
    assert windows[1].title == "Center → North"
    assert windows[1].spot_ids == [centre.id, north.id]


def test_back_to_back_stops_have_no_leg():
    windows = build_windows([stop(1, "09:00", None), stop(2, "10:00", None)], [], UTC)
    assert [w.kind for w in windows] == ["stop", "stop"] and windows[0].spot_ids == []


def test_stop_maps_to_nearest_spot_when_its_spot_is_gone(tmp_path):
    store = Store(tmp_path / "n.db")
    city = store.select_city(CITY, 6)
    north = store.spots(city.id)[1]
    s = stop(1, "09:00", 999).model_copy(update={"latitude": north.latitude + 0.001})
    (w,) = build_windows([s], store.spots(city.id), UTC)
    assert w.spot_ids == [north.id]


# --- judging ------------------------------------------------------------------------------------


def window(time="09:00", stay=60, spot_ids=(1,)):
    (w,) = build_windows([stop(1, time, None, stay)], [], UTC)
    return w.model_copy(update={"spot_ids": list(spot_ids)})


def test_rain_in_the_hour_makes_the_stop_amber():
    w = judge(window(), {1: forecast({2: "watch"})}, NOW, 4 * HOUR)
    assert (w.status, w.level, w.wet, w.source) == ("amber", "watch", True, "rules")
    assert hhmm(w.wet_from) == "09:00"


def test_dry_hours_are_green_and_other_hours_do_not_count():
    w = judge(window(), {1: forecast({4: "warning"})}, NOW, 4 * HOUR)
    assert (w.status, w.wet) == ("green", False)


def test_ensemble_eta_inside_the_window_makes_it_red():
    w = judge(window("10:00"), {1: forecast(final=ensemble("warning", 120))}, NOW, 4 * HOUR)
    assert (w.status, w.source, hhmm(w.wet_from)) == ("red", "ensemble", "10:10")
    rules_only = ensemble("warning", 120).model_copy(update={"method": "rules"})
    assert judge(window("10:00"), {1: forecast(final=rules_only)}, NOW, 4 * HOUR).status == "green"


def test_past_later_and_unknown():
    assert judge(window("06:00"), {}, NOW, 4 * HOUR).status == "past"
    assert judge(window("12:30"), {}, NOW, 4 * HOUR).status == "later"
    assert judge(window("09:00"), {}, NOW, 4 * HOUR).status == "unknown"


def test_simulation_overrides():
    w = judge(window(), {1: forecast()}, NOW, 4 * HOUR, simulated=True)
    assert (w.status, w.source) == ("red", "simulated")


# --- the cross-check service --------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


@pytest.fixture
def plan(tmp_path):
    store = Store(tmp_path / "n.db")
    city = store.select_city(CITY, 6)
    clock = Clock()
    hub = Hub()
    return PlanService(store, hub, cfg(), clock), store, store.spots(city.id)[0], hub, clock


def set_forecast(store, spot, levels, final=None, at=NOW):
    store.save_analysis(
        SpotAnalysis(
            spot_id=spot.id,
            computed_at=at,
            has_data=True,
            consensus=Consensus(consensus_score=90),
            hourly_risk=forecast(levels).hourly,
        )
    )
    if final:
        store.save_assessment(spot.id, final)


async def test_already_wet_window_raises_a_scheduled_alert_once(plan):
    plans, store, centre, hub, _ = plan
    set_forecast(store, centre, {2: "warning"}, ensemble("warning", 50))
    queue = hub.subscribe()
    await plans.save_stop(StopInput(time="09:00", spot_id=centre.id, label="Commute"))
    (alert,) = plans.alerts()
    assert alert.kind == "scheduled" and alert.level == "warning" and not alert.simulated
    assert alert.title == "Rain on your plan: Center (Commute)"
    assert alert.body.startswith("Your 09:00–10:00 stop expects heavy rain or a storm from 09:00")
    assert alert.body.endswith("Take cover.")
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert any(e.startswith("event: alert") for e in events)
    assert await plans.evaluate(NOW + 600) == []


async def test_dry_window_turning_wet_is_a_shift_and_alerts_again_after_drying(plan):
    plans, store, centre, _, _clock = plan
    set_forecast(store, centre, {})
    await plans.save_stop(StopInput(time="10:00", spot_id=centre.id))
    assert plans.alerts() == [] and plans.view().windows[0].status == "green"

    set_forecast(store, centre, {}, ensemble("watch", 110))
    (alert,) = await plans.evaluate(NOW + 60)
    assert alert.kind == "shift" and alert.title == "Sudden shift: Center turned wet"
    assert "(local models)" in alert.body

    set_forecast(store, centre, {})
    store.save_assessment(centre.id, ensemble("clear", None))
    assert await plans.evaluate(NOW + 120) == []
    set_forecast(store, centre, {3: "watch"})
    assert [a.kind for a in await plans.evaluate(NOW + 180)] == ["shift"]


async def test_stale_forecast_counts_as_unknown(plan):
    plans, store, centre, _, _ = plan
    set_forecast(store, centre, {2: "severe"}, at=NOW - 4 * HOUR)
    await plans.save_stop(StopInput(time="09:00", spot_id=centre.id))
    assert plans.view().windows[0].status == "unknown" and plans.alerts() == []


async def test_simulate_fires_the_real_alert_path(plan):
    plans, store, centre, _hub, _ = plan
    with pytest.raises(PlanError):
        await plans.simulate()
    set_forecast(store, centre, {})
    await plans.save_stop(StopInput(time="09:00", spot_id=centre.id))
    alert = await plans.simulate()
    assert (
        alert.simulated and alert.kind == "shift" and alert.body.endswith("This is a test alert.")
    )
    assert plans.view().windows[0].source == "simulated"
    assert len(plans.alerts()) == 1


async def test_simulate_works_for_a_stop_beyond_the_window(plan):
    plans, _, centre, _, _ = plan
    await plans.save_stop(StopInput(time="18:00", spot_id=centre.id))
    alert = await plans.simulate()
    assert alert.simulated and "18:00–19:00" in alert.body


async def test_stop_must_use_this_citys_spot(plan):
    plans, store, _, _, _ = plan
    other = store.select_city(CityChoice(name="Elsewhere", latitude=40, longitude=40), 6)
    foreign = store.spots(other.id)[0]
    store.select_city(CITY, 6)
    with pytest.raises(PlanError) as e:
        await plans.save_stop(StopInput(time="09:00", spot_id=foreign.id))
    assert e.value.status == 422


def test_hub_drops_oldest_for_a_stalled_page():
    hub = Hub(max_queue=2)
    q = hub.subscribe()
    for i in range(3):
        hub.publish("update", {"i": i})
    first, second = q.get_nowait(), q.get_nowait()
    assert first.endswith('{"i":1}\n\n') and second.endswith('{"i":2}\n\n')
    hub.unsubscribe(q)
    hub.publish("update", {})
    assert q.empty()


# --- HTTP ---------------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path):
    settings = Settings(ollama_models=[], db_path=tmp_path / "n.db")
    store = Store(settings.db_path)
    store.select_city(CITY, 6)
    service = NowcastService(settings, store, cfg(), aggregator=_NoData(), clock=lambda: NOW)
    with TestClient(create_app(service, poll=False)) as c:
        yield c, store


class _NoData:
    def __init__(self):
        self.status = {}

    def seed(self, series):
        pass

    async def refresh(self, spots, now):
        return {}


def test_plan_routes(client):
    c, store = client
    centre = store.spots(store.current_city().id)[0]
    assert c.get("/api/plan").json()["stops"] == []
    r = c.post("/api/plan/stops", json={"time": "09:00", "spot_id": centre.id, "label": "Work"})
    assert r.status_code == 201
    view = r.json()
    assert view["date"] == "2027-01-15" and view["timezone"] == "UTC"
    (s,) = view["stops"]
    assert (s["place"], s["label"]) == ("Center", "Work")
    assert view["windows"][0]["status"] == "unknown"

    edited = c.put(f"/api/plan/stops/{s['id']}", json={"time": "10:30", "spot_id": centre.id})
    assert edited.json()["stops"][0]["time"] == "10:30"
    assert (
        c.post("/api/plan/stops", json={"time": "25:00", "spot_id": centre.id}).status_code == 422
    )
    assert (
        c.put("/api/plan/stops/999", json={"time": "10:00", "spot_id": centre.id}).status_code
        == 404
    )

    alert = c.post("/api/plan/simulate").json()
    assert alert["simulated"]
    assert [a["id"] for a in c.get("/api/alerts").json()] == [alert["id"]]
    assert c.post(f"/api/alerts/{alert['id']}/dismiss").status_code == 204
    assert c.get("/api/alerts").json() == []
    assert len(c.get("/api/alerts?include_dismissed=true").json()) == 1
    assert c.delete(f"/api/plan/stops/{s['id']}").json()["stops"] == []


def test_refresh_waits_for_the_engine(client):
    c, _ = client
    assert c.post("/api/refresh").json() == {"last_refresh": NOW}


def test_old_database_gains_time_zone_column(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE cities (id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT"
        " NOT NULL DEFAULT '', admin1 TEXT NOT NULL DEFAULT '', latitude REAL NOT NULL,"
        " longitude REAL NOT NULL, created_at INTEGER NOT NULL)"
    )
    db.execute("INSERT INTO cities VALUES (1, 'Old', '', '', 1, 1, 0)")
    db.commit()
    db.close()
    store = Store(path)
    assert store.cities()[0].timezone == ""
    store.select_city(CityChoice(name="Old", timezone="Asia/Tokyo", latitude=1, longitude=1), 6)
    assert store.cities()[0].timezone == "Asia/Tokyo"
