"""SQLite persistence: places, their latest weather and results, shift events, recurring trips,
time-window watches and alerts.

Feature modules keep their own tables on the same connection (see `create_tables`).
"""

import json
import sqlite3
import threading
from pathlib import Path

from .engine.headline import Headline
from .schema import FinalAssessment, Series, ShiftDetected, SpotAnalysis

VERSION = 3  # 1 was the city-and-spots layout; 3 gave trips a way of travelling
SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, role TEXT NOT NULL DEFAULT '',
    lat REAL NOT NULL, lon REAL NOT NULL, timezone TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS series (
    spot_id INTEGER NOT NULL REFERENCES places(id) ON DELETE CASCADE, key TEXT NOT NULL,
    fetched_at INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (spot_id, key)
);
CREATE TABLE IF NOT EXISTS analyses (
    spot_id INTEGER PRIMARY KEY REFERENCES places(id) ON DELETE CASCADE, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessments (
    spot_id INTEGER PRIMARY KEY REFERENCES places(id) ON DELETE CASCADE, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, spot_id INTEGER NOT NULL REFERENCES places(id) ON DELETE CASCADE,
    status TEXT NOT NULL, updated_at INTEGER NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_spot ON events (spot_id, status);
CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, stops TEXT NOT NULL,
    depart TEXT NOT NULL, days TEXT NOT NULL, timezone TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'drive'
);
CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY AUTOINCREMENT, place_id INTEGER NOT NULL REFERENCES places(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, start TEXT NOT NULL, finish TEXT NOT NULL, days TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL UNIQUE, occurrence INTEGER NOT NULL,
    open INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
    label TEXT NOT NULL, headline TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS push (
    endpoint TEXT PRIMARY KEY, keys TEXT NOT NULL, created_at INTEGER NOT NULL
);
"""
OLD_TABLES = ["plan_alerts", "plan_window_state", "plan_stops", "events", "assessments",
              "analyses", "series", "spots", "settings", "cities"]  # fmt: skip
EVENT_HISTORY_SECONDS = 7 * 86400
ROLES = ("here", "home", "work")  # each held by at most one place; '' is any other saved place


class Store:
    def __init__(self, path: Path | str):
        self.path = None if str(path) == ":memory:" else Path(path)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.lock = threading.Lock()
        if self.db.execute("PRAGMA user_version").fetchone()[0] < VERSION:
            self._upgrade()

    def _upgrade(self) -> None:
        """Creates the tables. A city-and-spots database is backed up, then its city centres
        and pins become saved places."""
        tables = {
            r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        old: list[dict] = []
        if "cities" in tables:
            old = [
                dict(r)
                for r in self.db.execute(
                    "SELECT CASE s.kind WHEN 'auto' THEN c.name ELSE s.name END AS name,"
                    " s.latitude AS lat, s.longitude AS lon, c.timezone AS timezone"
                    " FROM spots s JOIN cities c ON c.id = s.city_id"
                    " WHERE s.kind != 'auto' OR s.name = 'Center' ORDER BY s.id"
                )
            ]
            if self.path:
                with sqlite3.connect(self.path.with_suffix(".before-upgrade.db")) as copy:
                    self.db.backup(copy)
                copy.close()
        drop = (
            "".join(f"DROP TABLE IF EXISTS {t};" for t in OLD_TABLES) if "cities" in tables else ""
        )
        self.db.executescript(
            f"PRAGMA foreign_keys = OFF; BEGIN; {drop} {SCHEMA}"
            f" PRAGMA user_version = {VERSION}; COMMIT; PRAGMA foreign_keys = ON;"
        )
        trip_columns = {r[1] for r in self.db.execute("PRAGMA table_info(trips)")}
        if "mode" not in trip_columns:
            self.db.execute("ALTER TABLE trips ADD COLUMN mode TEXT NOT NULL DEFAULT 'drive'")
            self.db.commit()
        for p in old:
            self.insert_place(p["name"], "", p["lat"], p["lon"], p["timezone"] or "UTC")

    def close(self) -> None:
        self.db.close()

    # --- for feature modules that keep their own tables on this connection -------------------

    def execute(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        return self._run(sql, args)

    def query(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        return self._all(sql, args)

    def create_tables(self, script: str) -> None:
        with self.lock, self.db:
            self.db.executescript(script)

    def _run(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self.lock, self.db:
            return self.db.execute(sql, args)

    def _all(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        return [dict(r) for r in self._all(sql, args)]

    def _one(self, sql: str, args: tuple = ()) -> dict | None:
        return next(iter(self._rows(sql, args)), None)

    # --- places ------------------------------------------------------------------------------

    _PLACE = "SELECT id, name, role, lat, lon, timezone FROM places"
    _ORDER = " ORDER BY CASE role WHEN 'here' THEN 0 WHEN 'home' THEN 1 WHEN 'work' THEN 2 ELSE 3 END, id"

    def places(self) -> list[dict]:
        return self._rows(self._PLACE + self._ORDER)

    def place(self, place_id: int) -> dict | None:
        return self._one(f"{self._PLACE} WHERE id = ?", (place_id,))

    def place_with_role(self, role: str) -> dict | None:
        return self._one(f"{self._PLACE} WHERE role = ?", (role,))

    def insert_place(self, name: str, role: str, lat: float, lon: float, timezone: str) -> dict:
        with self.lock, self.db:
            if role:
                self.db.execute("UPDATE places SET role = '' WHERE role = ?", (role,))
            new = self.db.execute(
                "INSERT INTO places (name, role, lat, lon, timezone) VALUES (?, ?, ?, ?, ?)",
                (name, role, lat, lon, timezone),
            ).lastrowid
        return self.place(new)

    def update_place(self, place_id: int, name: str, role: str) -> None:
        with self.lock, self.db:
            if role:
                self.db.execute(
                    "UPDATE places SET role = '' WHERE role = ? AND id != ?", (role, place_id)
                )
            self.db.execute(
                "UPDATE places SET name = ?, role = ? WHERE id = ?", (name, role, place_id)
            )

    def move_place(self, place_id: int, name: str, lat: float, lon: float, timezone: str) -> None:
        """Somewhere new: what was known about the old position no longer applies."""
        with self.lock, self.db:
            self.db.execute(
                "UPDATE places SET name = ?, lat = ?, lon = ?, timezone = ? WHERE id = ?",
                (name, lat, lon, timezone, place_id),
            )
            for table in ("series", "analyses", "assessments", "events"):
                self.db.execute(f"DELETE FROM {table} WHERE spot_id = ?", (place_id,))

    def delete_place(self, place_id: int) -> bool:
        return self._run("DELETE FROM places WHERE id = ?", (place_id,)).rowcount > 0

    # --- weather and results -----------------------------------------------------------------

    def _exists(self, place_id: int) -> bool:
        return bool(self.db.execute("SELECT 1 FROM places WHERE id = ?", (place_id,)).fetchone())

    def save_series(self, series: list[Series]) -> None:
        with self.lock, self.db:
            self.db.executemany(
                "INSERT INTO series (spot_id, key, fetched_at, body) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(spot_id, key) DO UPDATE SET fetched_at = excluded.fetched_at,"
                " body = excluded.body",
                [
                    (s.spot_id, s.key, s.fetched_at, s.model_dump_json())
                    for s in series
                    if self._exists(s.spot_id)
                ],
            )

    def series(self, place_id: int) -> list[Series]:
        rows = self._all("SELECT body FROM series WHERE spot_id = ? ORDER BY key", (place_id,))
        return [Series.model_validate_json(r["body"]) for r in rows]

    def save_analysis(self, analysis: SpotAnalysis) -> None:
        self._upsert("analyses", analysis.spot_id, analysis.model_dump_json())

    def analysis(self, place_id: int) -> SpotAnalysis | None:
        rows = self._all("SELECT body FROM analyses WHERE spot_id = ?", (place_id,))
        return SpotAnalysis.model_validate_json(rows[0]["body"]) if rows else None

    def save_assessment(self, place_id: int, final: FinalAssessment) -> None:
        self._upsert("assessments", place_id, final.model_dump_json())

    def assessment(self, place_id: int) -> FinalAssessment | None:
        rows = self._all("SELECT body FROM assessments WHERE spot_id = ?", (place_id,))
        return FinalAssessment.model_validate_json(rows[0]["body"]) if rows else None

    def _upsert(self, table: str, place_id: int, body: str) -> None:
        with self.lock, self.db:
            if self._exists(place_id):
                self.db.execute(
                    f"INSERT INTO {table} (spot_id, body) VALUES (?, ?)"
                    " ON CONFLICT(spot_id) DO UPDATE SET body = excluded.body",
                    (place_id, body),
                )

    # --- shift events ------------------------------------------------------------------------

    def active_events(self, place_id: int) -> list[ShiftDetected]:
        return self.events(spot_id=place_id, status="active")

    def events(
        self, spot_id: int | None = None, status: str | None = None, limit: int = 100
    ) -> list[ShiftDetected]:
        sql, args = "SELECT id, body FROM events WHERE 1 = 1", []
        if spot_id is not None:
            sql, args = sql + " AND spot_id = ?", [*args, spot_id]
        if status:
            sql, args = sql + " AND status = ?", [*args, status]
        rows = self._all(sql + " ORDER BY updated_at DESC, id DESC LIMIT ?", (*args, limit))
        return [
            ShiftDetected.model_validate_json(r["body"]).model_copy(update={"id": r["id"]})
            for r in rows
        ]

    def save_event(self, event: ShiftDetected) -> ShiftDetected:
        """Inserts an event without an id, updates one with an id. Returns it with its id."""
        if event.id is None:
            with self.lock, self.db:
                if not self._exists(event.spot_id):
                    return event
                new_id = self.db.execute(
                    "INSERT INTO events (spot_id, status, updated_at, body) VALUES (?, ?, ?, '')",
                    (event.spot_id, event.status, event.updated_at),
                ).lastrowid
            event = event.model_copy(update={"id": new_id})
        self._run(
            "UPDATE events SET status = ?, updated_at = ?, body = ? WHERE id = ?",
            (event.status, event.updated_at, event.model_dump_json(), event.id),
        )
        return event

    def prune(self, now: int) -> None:
        with self.lock, self.db:
            self.db.execute(
                "DELETE FROM events WHERE status != 'active' AND updated_at < ?",
                (now - EVENT_HISTORY_SECONDS,),
            )
            # Past alerts are never shown again; without this the table only grows.
            self.db.execute(
                "DELETE FROM alerts WHERE expires_at < ?", (now - EVENT_HISTORY_SECONDS,)
            )

    # --- recurring trips. days: digits, 0 = Monday ------------------------------------------

    def trips(self) -> list[dict]:
        rows = self._rows("SELECT * FROM trips ORDER BY depart, id")
        return [r | {"stops": json.loads(r["stops"])} for r in rows]

    def trip(self, trip_id: int) -> dict | None:
        return next((t for t in self.trips() if t["id"] == trip_id), None)

    def insert_trip(
        self, name: str, stops: list[dict], depart: str, days: str, timezone: str,
        mode: str = "drive",
    ) -> dict:  # fmt: skip
        new = self._run(
            "INSERT INTO trips (name, stops, depart, days, timezone, mode)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (name, json.dumps(stops), depart, days, timezone, mode),
        ).lastrowid
        return self.trip(new)

    def update_trip(
        self, trip_id: int, name: str, stops: list[dict], depart: str, days: str, timezone: str,
        mode: str = "drive",
    ) -> None:  # fmt: skip
        self._run(
            "UPDATE trips SET name = ?, stops = ?, depart = ?, days = ?, timezone = ?, mode = ?"
            " WHERE id = ?",
            (name, json.dumps(stops), depart, days, timezone, mode, trip_id),
        )

    def delete_trip(self, trip_id: int) -> None:
        self._run("DELETE FROM trips WHERE id = ?", (trip_id,))

    # --- watches: "tell me about <kind> at this place between these times" ------------------

    # --- phones that get alerts by push ------------------------------------------------------

    def add_push(self, endpoint: str, keys: dict, now: int) -> None:
        self._run(
            "INSERT OR REPLACE INTO push (endpoint, keys, created_at) VALUES (?, ?, ?)",
            (endpoint, json.dumps(keys), now),
        )

    def remove_push(self, endpoint: str) -> None:
        self._run("DELETE FROM push WHERE endpoint = ?", (endpoint,))

    def push_subscriptions(self) -> list[dict]:
        return self._rows("SELECT * FROM push ORDER BY created_at")

    def watches(self) -> list[dict]:
        return self._rows("SELECT * FROM watches ORDER BY start, id")

    def watch(self, watch_id: int) -> dict | None:
        return self._one("SELECT * FROM watches WHERE id = ?", (watch_id,))

    def insert_watch(self, place_id: int, kind: str, start: str, finish: str, days: str) -> dict:
        new = self._run(
            "INSERT INTO watches (place_id, kind, start, finish, days) VALUES (?, ?, ?, ?, ?)",
            (place_id, kind, start, finish, days),
        ).lastrowid
        return self.watch(new)

    def delete_watch(self, watch_id: int) -> None:
        self._run("DELETE FROM watches WHERE id = ?", (watch_id,))

    # --- alerts: at most one per subject ("place:3", "trip:1", "watch:2", "test") -----------

    def alert(self, subject: str) -> dict | None:
        return self._alert(self._one("SELECT * FROM alerts WHERE subject = ?", (subject,)))

    def open_alerts(self, now: int) -> list[dict]:
        rows = self._rows(
            "SELECT * FROM alerts WHERE open = 1 AND expires_at > ? ORDER BY id", (now,)
        )
        return [self._alert(r) for r in rows]

    @staticmethod
    def _alert(row: dict | None) -> dict | None:
        return row and row | {"headline": Headline.model_validate_json(row["headline"])}

    def raise_alert(
        self, subject: str, occurrence: int, label: str, headline: Headline, now: int, expires: int
    ) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM alerts WHERE subject = ?", (subject,))
            self.db.execute(
                "INSERT INTO alerts (subject, occurrence, created_at, expires_at, label, headline)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (subject, occurrence, now, expires, label, headline.model_dump_json()),
            )

    def revise_alert(self, subject: str, label: str, headline: Headline, expires: int) -> None:
        self._run(
            "UPDATE alerts SET label = ?, headline = ?, expires_at = ? WHERE subject = ?",
            (label, headline.model_dump_json(), expires, subject),
        )

    def delete_alert(self, subject: str) -> None:
        self._run("DELETE FROM alerts WHERE subject = ?", (subject,))

    def dismiss_alert(self, alert_id: int) -> bool:
        """Kept, closed, so the same news is not raised again."""
        return self._run("UPDATE alerts SET open = 0 WHERE id = ?", (alert_id,)).rowcount > 0
