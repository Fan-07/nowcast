from nowcast.schema import CityChoice
from nowcast.store import Store

BERLIN = CityChoice(name="Berlin", country="Germany", latitude=52.52, longitude=13.405)
PARIS = CityChoice(name="Paris", country="France", latitude=48.85, longitude=2.35)


def test_current_city_and_pins_survive_reopen(tmp_path):
    path = tmp_path / "n.db"
    store = Store(path)
    city = store.select_city(BERLIN, offset_km=6)
    assert [s.name for s in store.spots(city.id)] == ["Center", "North", "South", "East", "West"]
    pin = store.add_pin(city.id, "Office", 52.5, 13.4)
    store.close()

    store = Store(path)
    assert store.current_city().name == "Berlin"
    names = [s.name for s in store.spots(store.current_city().id)]
    assert names[-1] == "Office" and pin.kind == "pin"


def test_switching_back_reuses_city_and_pins(tmp_path):
    store = Store(tmp_path / "n.db")
    berlin = store.select_city(BERLIN, offset_km=6)
    store.add_pin(berlin.id, "Office", 52.5, 13.4)
    store.select_city(PARIS, offset_km=6)
    assert store.current_city().name == "Paris"
    again = store.select_city(BERLIN, offset_km=6)
    assert again.id == berlin.id
    assert len(store.spots(berlin.id)) == 6
    assert [c.name for c in store.cities()] == ["Berlin", "Paris"]


def test_pin_without_name_is_numbered(tmp_path):
    store = Store(tmp_path / "n.db")
    city = store.select_city(BERLIN, offset_km=6)
    assert store.add_pin(city.id, "", 52.5, 13.4).name == "Pin 1"
    assert store.add_pin(city.id, " ", 52.5, 13.4).name == "Pin 2"


def test_delete_spot(tmp_path):
    store = Store(tmp_path / "n.db")
    city = store.select_city(BERLIN, offset_km=6)
    pin = store.add_pin(city.id, "x", 52.5, 13.4)
    assert store.delete_spot(pin.id)
    assert not store.delete_spot(pin.id)
    assert len(store.spots(city.id)) == 5
