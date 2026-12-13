from helpers import BASE as H0
from helpers import HOUR as H
from helpers import NOW
from helpers import columns as series
from helpers import repeat as flat
from nowcast.config import load_engine_config
from nowcast.engine.headline import place_headline, window_headline
from nowcast.engine.outlook import day_condition, outlook_at, outlooks
from nowcast.schema import Reading
from nowcast.slm.ensemble import FinalAssessment

CFG = load_engine_config()
DRY = {"precipitation": flat(0, 12), "weather_code": flat(1, 12), "cloud_cover": flat(10, 12)}


def rain(mm, start, hours=12, **extra):
    """Dry, then `mm` in every hour from H0 + start hours (rows begin 3 hours before H0)."""
    amounts = [mm if h - 3 > start else 0 for h in range(hours)]
    return dict(DRY, precipitation=amounts, **extra)


def look(*s, hours=5, assessment=None):
    return outlooks(list(s), NOW, hours, CFG, assessment)


def test_sources_are_blended_by_their_middle_value():
    s = [series(m, temperature_2m=flat(t, 12), **DRY) for m, t in (("a", 10), ("b", 12), ("c", 30))]
    o = look(*s)[0]
    assert (o.temperature, o.condition, o.at) == (12, "clear", H0)


def test_half_the_sources_make_it_rain_and_fewer_do_not():
    wet, dry = series("w", **rain(1, 1)), [series(m, **DRY) for m in "ab"]
    assert [o.condition for o in look(wet, dry[0])] == ["clear", "rain", "rain", "rain", "rain"]
    assert {o.condition for o in look(wet, *dry)} == {"clear"}


def test_one_source_is_enough_for_a_storm_or_a_downpour():
    dry = [series(m, **DRY) for m in "ab"]
    storm = series("w", **{**rain(1, 1), "weather_code": flat(95, 12)})
    assert look(storm, *dry)[2].condition == "storm"
    assert look(series("w", **rain(6, 1)), *dry)[2].condition == "heavy_rain"


def test_local_models_can_side_with_a_minority_inside_the_nowcast_window_only():
    s = [series("w", **rain(1, -3)), series("a", **DRY), series("b", **DRY)]
    voice = FinalAssessment(
        risk_level="watch",
        shift_eta_minutes=0,
        rain_probability_adjusted=70,
        source_discrepancy_note="none",
        actionable_summary="Rain soon.",
        method="ensemble",
        computed_at=NOW,
    )
    found = [o.condition for o in look(*s, hours=7, assessment=voice)]
    assert found == ["rain"] * 5 + ["clear"] * 2


def test_nothing_is_made_up_past_the_end_of_the_forecast():
    assert len(look(series("a", **DRY), hours=24)) == 8
    assert outlook_at([series("a", **DRY)], H0 + 40 * H, CFG) is None


def test_headline_names_the_next_change_and_its_end():
    amounts = [0, 0, 0, 0, 0, 0, 2, 2, 0, 0, 0, 0]
    s = [series("a", **dict(DRY, precipitation=amounts))]
    h = place_headline(look(*s), s, NOW)
    assert (h.kind, h.phase, h.severity) == ("rain", "starting", 1)
    assert (h.starts_at, h.ends_at) == (H0 + 2 * H, H0 + 4 * H)


def test_fine_detail_sharpens_the_start_even_within_this_hour():
    s = series("a", **rain(2, 0))
    s.minutely_15 = [
        Reading(valid_at=H0 + k * 900, precipitation=0.5 if k >= 4 else 0) for k in range(9)
    ]
    h = place_headline(look(s), [s], NOW)
    assert (h.kind, h.starts_at) == ("rain", H0 + 3 * 900)


def test_rain_already_falling_says_when_it_ends_and_never_interrupts():
    s = [series("a", **dict(DRY, precipitation=[2, 2, 2, 2, 2, 0, 0, 0, 0, 0, 0, 0]))]
    h = place_headline(look(*s), s, NOW)
    assert (h.phase, h.starts_at, h.severity) == ("ending", H0 + H, 0)


def test_a_storm_behind_the_rain_is_still_announced():
    codes = [61] * 6 + [95] * 6
    s = [series("a", **dict(DRY, precipitation=flat(1, 12), weather_code=codes))]
    h = place_headline(look(*s), s, NOW)
    assert (h.kind, h.phase, h.starts_at) == ("storm", "starting", H0 + 2 * H)


def test_heavy_cloud_on_a_fine_day_is_mentioned_quietly():
    s = [series("a", **dict(DRY, cloud_cover=[10] * 6 + [95] * 6))]
    h = place_headline(look(*s), s, NOW)
    assert (h.kind, h.severity, h.starts_at) == ("cloudy", 0, H0 + 3 * H)
    assert place_headline(look(series("a", **DRY)), s, NOW) is None


def test_a_window_only_reports_what_was_asked_for():
    s = [series("a", **rain(1, 2))]
    hours = look(*s)
    assert window_headline(hours, H0, H0 + 2 * H, "rain", NOW) is None
    assert window_headline(hours, H0 + H, H0 + 4 * H, "storm", NOW) is None
    assert window_headline(hours, H0 + H, H0 + 4 * H, "any", NOW).starts_at == H0 + 2 * H


def test_a_day_is_wet_only_when_rain_is_likely():
    assert day_condition(81, 94, 9.4, 80) == "rain"
    assert day_condition(51, 37, 0.3, 20) == "clear"
    assert day_condition(65, 90, 40, 100) == "heavy_rain"
    assert day_condition(None, None, None, None) == "partly"
