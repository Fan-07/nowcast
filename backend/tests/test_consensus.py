from helpers import BASE, HOUR, NOW, cfg, flat, ramp
from nowcast.engine.consensus import find_conflicts, score_consensus


def test_identical_sources_fully_agree():
    c = score_consensus([flat("ECMWF"), flat("GFS"), flat("ICON")], NOW, cfg())
    assert c.consensus_score == 100
    assert [h.score for h in c.hours] == [100] * 4
    assert c.sources == ["ECMWF", "GFS", "ICON"]


def test_divergent_sources_score_lower_and_worst_hour_wins():
    wet = ramp("ICON", "precipitation_probability", {2: 90.0})
    c = score_consensus([flat("GFS"), wet], NOW, cfg())
    by_hour = {h.valid_at: h.score for h in c.hours}
    assert by_hour[BASE + 2 * HOUR] < 100 and by_hour[BASE + HOUR] == 100
    assert c.consensus_score == by_hour[BASE + 2 * HOUR]
    detail = c.hours[1].breakdown["rain_chance"]
    assert detail.spread == 85 and detail.values == {"GFS": 5.0, "ICON": 90.0}
    assert 0 <= c.consensus_score <= 100


def test_single_source():
    assert score_consensus([flat("GFS")], NOW, cfg()).consensus_score is None
    assert find_conflicts([flat("GFS")], NOW, cfg()) == []


def test_conflict_text_names_each_side():
    icon = ramp("ICON", "precipitation_probability", {2: 80.0})
    wapi = ramp("WeatherAPI", "precipitation_probability", {2: 75.0}, provider="weatherapi")
    icon.hourly[5].weather_code = 81  # hour +2 is the sixth row (-3..+6)
    gfs = flat("GFS")
    (c,) = find_conflicts([gfs, icon, wapi], NOW, cfg())
    assert c.signal == "rain_chance" and c.lead_minutes == 110
    assert c.text == (
        "ICON (80%) and WeatherAPI (75%) show a high chance of convective rain in 110 min; "
        "GFS (5%) stays low."
    )
    assert [s.label for s in c.high] == ["ICON", "WeatherAPI"]


def test_gust_conflict_by_gap_and_plain_rain():
    windy = ramp("ICON", "wind_gusts_10m", {1: 50.0})
    conflicts = find_conflicts([flat("GFS"), windy], NOW, cfg())
    assert [c.signal for c in conflicts] == ["gusts"]
    assert conflicts[0].text == (
        "ICON (50 km/h) shows much stronger gusts in 50 min; GFS (15 km/h) is calmer."
    )


def test_no_conflict_when_only_mildly_different():
    a = ramp("ICON", "precipitation_probability", {2: 40.0})
    assert find_conflicts([flat("GFS"), a], NOW, cfg()) == []
