from helpers import BASE, HOUR, NOW, cfg, flat, ramp
from nowcast.engine.analysis import analyse_spot
from nowcast.engine.events import reconcile

DROP = {0: 1010.0, 1: 1009.0, 2: 1007.5}


def test_shift_lists_agreeing_and_disagreeing_models():
    a = analyse_spot(
        7,
        [
            flat("ECMWF"),
            ramp("GFS", "surface_pressure", DROP),
            ramp("ICON", "surface_pressure", DROP),
        ],
        NOW,
        cfg(),
    )
    (e,) = a.shifts
    assert e.type == "ShiftDetected" and e.spot_id == 7 and e.signal == "pressure"
    assert [m.label for m in e.models_agree] == ["GFS", "ICON"]
    assert e.models_disagree == ["ECMWF"]
    assert (e.change, e.unit, e.window_hours) == (-2.5, "hPa", 2)
    assert (e.expected_at, e.eta_minutes, e.status) == (BASE + 2 * HOUR, 110, "active")


def test_no_shift_when_calm():
    assert analyse_spot(1, [flat("GFS"), flat("ICON")], NOW, cfg()).shifts == []


def test_reconcile_updates_creates_passes_and_clears():
    first = analyse_spot(1, [ramp("GFS", "surface_pressure", DROP)], NOW, cfg()).shifts[0]
    first = first.model_copy(update={"id": 5})
    later = NOW + 600
    again = analyse_spot(1, [ramp("GFS", "surface_pressure", DROP)], later, cfg()).shifts
    r = reconcile([first], again, later)
    assert [e.id for e in r.updated] == [5] and r.created == [] and not r.fired
    assert r.updated[0].first_detected_at == NOW and r.updated[0].updated_at == later

    r = reconcile([first], [], first.expected_at + 60)
    assert r.expired[0].status == "passed"
    r = reconcile([first], [], NOW + 60)
    assert r.expired[0].status == "cleared"
    r = reconcile([], again, later)
    assert len(r.created) == 1 and r.fired


def test_no_data_means_no_analysis():
    stale = flat("GFS")
    stale.fetched_at = NOW - 4 * HOUR
    a = analyse_spot(1, [stale], NOW, cfg())
    assert not a.has_data and a.rules is None
