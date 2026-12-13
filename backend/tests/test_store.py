import sqlite3

from helpers import NOW, flat
from nowcast.engine.headline import Headline
from nowcast.store import VERSION, Store

OLD = """
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE cities (id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL DEFAULT '',
    admin1 TEXT NOT NULL DEFAULT '', timezone TEXT NOT NULL DEFAULT '', latitude REAL NOT NULL,
    longitude REAL NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE spots (id INTEGER PRIMARY KEY, city_id INTEGER NOT NULL, name TEXT NOT NULL,
    kind TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL);
CREATE TABLE plan_stops (id INTEGER PRIMARY KEY);
INSERT INTO cities VALUES (1, 'Mumbai', 'India', '', 'Asia/Kolkata', 19.07, 72.88, 0);
INSERT INTO spots VALUES (1, 1, 'Center', 'auto', 19.07, 72.88), (2, 1, 'North', 'auto', 19.13, 72.88),
    (3, 1, 'Office', 'pin', 19.1, 72.9);
"""


def test_an_old_database_is_backed_up_and_its_city_and_pins_become_places(tmp_path):
    path = tmp_path / "nowcast.db"
    with sqlite3.connect(path) as db:
        db.executescript(OLD)
    db.close()
    store = Store(path)
    assert [(p["name"], p["timezone"]) for p in store.places()] == [
        ("Mumbai", "Asia/Kolkata"),
        ("Office", "Asia/Kolkata"),
    ]
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == VERSION
    tables = {r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not tables & {"cities", "spots", "plan_stops"}
    assert (tmp_path / "nowcast.before-upgrade.db").exists()
    store.close()
    assert len(Store(path).places()) == 2  # opening again changes nothing


def test_places_sort_by_role_and_a_role_moves(tmp_path):
    store = Store(tmp_path / "n.db")
    a = store.insert_place("Cafe", "", 1, 1, "UTC")
    b = store.insert_place("Home", "home", 2, 2, "UTC")
    here = store.insert_place("Your location", "here", 3, 3, "UTC")
    assert [p["id"] for p in store.places()] == [here["id"], b["id"], a["id"]]
    store.update_place(a["id"], "Cafe", "home")
    assert store.place(b["id"])["role"] == "" and store.place(a["id"])["role"] == "home"


def test_moving_a_place_drops_what_was_known_there(tmp_path):
    store = Store(tmp_path / "n.db")
    p = store.insert_place("Your location", "here", 1, 1, "UTC")
    store.save_series([flat("ECMWF").model_copy(update={"spot_id": p["id"]})])
    store.move_place(p["id"], "Your location", 2, 2, "UTC")
    assert store.series(p["id"]) == [] and store.place(p["id"])["lat"] == 2


def test_alerts_keep_one_per_subject_and_dismissed_ones_stay_closed(tmp_path):
    store = Store(tmp_path / "n.db")
    news = Headline(kind="rain", phase="starting", starts_at=NOW, severity=1)
    store.raise_alert("place:1", 0, "Home", news, NOW, NOW + 3600)
    store.raise_alert("place:1", 0, "Home", news, NOW, NOW + 3600)
    (a,) = store.open_alerts(NOW)
    assert store.dismiss_alert(a["id"]) and store.open_alerts(NOW) == []
    assert store.alert("place:1")["open"] == 0
    assert store.open_alerts(NOW + 7200) == []


def test_feature_modules_can_keep_their_own_tables(tmp_path):
    store = Store(tmp_path / "n.db")
    store.create_tables("CREATE TABLE IF NOT EXISTS distress_x (id INTEGER PRIMARY KEY, v TEXT);")
    store.execute("INSERT INTO distress_x (v) VALUES (?)", ("ok",))
    assert store.query("SELECT v FROM distress_x")[0]["v"] == "ok"
