from helpers import NOW, cfg, flat, ramp
from nowcast.engine.analysis import analyse_spot


def rules(*series):
    return analyse_spot(1, list(series), NOW, cfg()).rules


def test_calm_is_clear():
    r = rules(flat("GFS"), flat("ICON"))
    assert (r.risk_level, r.shift_eta_minutes, r.rain_probability_adjusted) == ("clear", None, 5)
    assert r.actionable_summary == "No significant change expected in the next 4 hours."
    assert r.source_discrepancy_note == "GFS and ICON broadly agree on the next 4 hours."


def test_two_sources_agreeing_on_heavy_rain_is_a_warning():
    r = rules(flat("GFS", precipitation=6.0), flat("ICON", precipitation=6.0))
    assert r.risk_level == "warning" and r.shift_eta_minutes == 50
    assert r.actionable_summary.startswith("Expect rain up to 6 mm/h starting in about 50 min")


def test_lone_source_counts_one_level_lower():
    assert rules(flat("GFS"), flat("ICON", precipitation=6.0)).risk_level == "watch"
    assert rules(flat("GFS"), flat("ICON", weather_code=99)).risk_level == "warning"


def test_shift_alone_raises_a_watch():
    r = rules(ramp("GFS", "surface_pressure", {0: 1010.0, 2: 1007.0}))
    assert r.risk_level == "watch" and r.shift_eta_minutes == 110
    assert "a rapid pressure drop" in r.actionable_summary
    assert r.source_discrepancy_note.startswith("Only GFS is reporting")


def test_three_hourly_source_counts_for_each_hour_it_covers():
    owm = flat("OWM", provider="openweathermap", precipitation_probability=70.0)
    owm.step_minutes = 180
    r = rules(flat("GFS"), owm)
    assert r.rain_probability_adjusted == round((5 + 70) / 2)
