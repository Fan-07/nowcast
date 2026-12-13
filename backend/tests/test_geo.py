import math

from nowcast.geo import distance_km, generate_spots


def test_five_spots_around_centre():
    spots = generate_spots(48.0, 11.0, 6)
    assert [s["name"] for s in spots] == ["Center", "North", "South", "East", "West"]
    centre = spots[0]
    assert (centre["latitude"], centre["longitude"]) == (48.0, 11.0)
    for s in spots[1:]:
        assert math.isclose(distance_km(48.0, 11.0, s["latitude"], s["longitude"]), 6, abs_tol=0.05)
    north, east = spots[1], spots[3]
    assert north["latitude"] > 48 and north["longitude"] == 11.0
    assert east["longitude"] > 11 and east["latitude"] == 48.0


def test_spots_wrap_and_clamp_near_edges():
    spots = generate_spots(89.99, 179.99, 6)
    for s in spots:
        assert -90 <= s["latitude"] <= 90
        assert -180 <= s["longitude"] <= 180
