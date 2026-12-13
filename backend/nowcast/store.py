"""SQLite persistence: cities, spots, the latest data and results, and ShiftDetected events."""

import sqlite3
import threading
import time
from pathlib import Path

from .geo import generate_spots
from .schema import City, CityChoice, FinalAssessment, Series, ShiftDetected, Spot, SpotAnalysis

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cities (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL DEFAULT '',
    admin1 TEXT NOT NULL DEFAULT '', timezone TEXT NOT NULL DEFAULT '',
    latitude REAL NOT NULL, longitude REAL NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS spots (
    id INTEGER PRIMARY KEY, city_id INTEGER NOT NULL REFERENCES cities(id) ON DELETE CASCADE,
    name TEXT NOT NULL, kind TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS series (
    spot_id INTEGER NOT NULL REFERENCES spots(id) ON DELETE CASCADE, key TEXT NOT NULL,
    fetched_at INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (spot_id, key)
);
CREATE TABLE IF NOT EXISTS analyses (
    spot_id INTEGER PRIMARY KEY REFERENCES spots(id) ON DELETE CASCADE, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessments (
    spot_id INTEGER PRIMARY KEY REFERENCES spots(id) ON DELETE CASCADE, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, spot_id INTEGER NOT NULL REFERENCES spots(id) ON DELETE CASCADE,
    status TEXT NOT NULL, updated_at INTEGER NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_spot ON events (spot_id, status);
"""
SAME_CITY_DEG = 0.01  # choosing a city within ~1 km of a saved one reuses it and its pins


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        self._migrate()
        self.lock = threading.Lock()

    def _migrate(self) -> None:
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(cities)")}
        if "timezone" not in columns:
            with self.db:
                self.db.execute("ALTER TABLE cities ADD COLUMN timezone TEXT NOT NULL DEFAULT ''")

    def close(self) -> None:
        self.db.close()

    def execute(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        """For feature modules that keep their own tables on this connection."""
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

    # --- cities and spots --------------------------------------------------------------------

    def cities(self) -> list[City]:
        return [
            City(**dict(r))
            for r in self._all(
                "SELECT id, name, country, admin1, timezone, latitude, longitude FROM cities ORDER BY id"
            )
        ]

    def city(self, city_id: int) -> City | None:
        return next((c for c in self.cities() if c.id == city_id), None)

    def current_city(self) -> City | None:
        rows = self._all("SELECT value FROM settings WHERE key = 'current_city'")
        return self.city(int(rows[0]["value"])) if rows else None

    def select_city(self, choice: CityChoice, offset_km: float) -> City:
        existing = next(
            (
                c
                for c in self.cities()
                if abs(c.latitude - choice.latitude) < SAME_CITY_DEG
                and abs(c.longitude - choice.longitude) < SAME_CITY_DEG
            ),
            None,
        )
        if existing:
            city_id = existing.id
            if choice.timezone and not existing.timezone:
                self._run("UPDATE cities SET timezone = ? WHERE id = ?", (choice.timezone, city_id))
        else:
            with self.lock, self.db:
                city_id = self.db.execute(
                    "INSERT INTO cities (name, country, admin1, timezone, latitude, longitude, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        choice.name,
                        choice.country,
                        choice.admin1,
                        choice.timezone,
                        choice.latitude,
                        choice.longitude,
                        int(time.time()),
                    ),
                ).lastrowid
                self.db.executemany(
                    "INSERT INTO spots (city_id, name, kind, latitude, longitude)"
                    " VALUES (?, ?, 'auto', ?, ?)",
                    [
                        (city_id, s["name"], s["latitude"], s["longitude"])
                        for s in generate_spots(choice.latitude, choice.longitude, offset_km)
                    ],
                )
        self._run(
            "INSERT INTO settings (key, value) VALUES ('current_city', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(city_id),),
        )
        return self.city(city_id)

    def spots(self, city_id: int) -> list[Spot]:
        return [
            Spot(**dict(r))
            for r in self._all("SELECT * FROM spots WHERE city_id = ? ORDER BY id", (city_id,))
        ]

    def spot(self, spot_id: int) -> Spot | None:
        rows = self._all("SELECT * FROM spots WHERE id = ?", (spot_id,))
        return Spot(**dict(rows[0])) if rows else None

    def add_pin(self, city_id: int, name: str, lat: float, lon: float) -> Spot:
        name = name.strip()
        if not name:
            count = len([s for s in self.spots(city_id) if s.kind == "pin"])
            taken = {s.name for s in self.spots(city_id)}
            n = count + 1
            while f"Pin {n}" in taken:
                n += 1
            name = f"Pin {n}"
        spot_id = self._run(
            "INSERT INTO spots (city_id, name, kind, latitude, longitude) VALUES (?, ?, 'pin', ?, ?)",
            (city_id, name[:60], lat, lon),
        ).lastrowid
        return self.spot(spot_id)

    def delete_spot(self, spot_id: int) -> bool:
        return self._run("DELETE FROM spots WHERE id = ?", (spot_id,)).rowcount > 0

    # --- data and results --------------------------------------------------------------------

    def save_series(self, series: list[Series]) -> None:
        with self.lock, self.db:
            self.db.executemany(
                "INSERT INTO series (spot_id, key, fetched_at, body) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(spot_id, key) DO UPDATE SET fetched_at = excluded.fetched_at,"
                " body = excluded.body",
                [
                    (s.spot_id, s.key, s.fetched_at, s.model_dump_json())
                    for s in series
                    if self.db.execute("SELECT 1 FROM spots WHERE id = ?", (s.spot_id,)).fetchone()
                ],
            )

    def series(self, spot_id: int) -> list[Series]:
        rows = self._all("SELECT body FROM series WHERE spot_id = ? ORDER BY key", (spot_id,))
        return [Series.model_validate_json(r["body"]) for r in rows]

    def save_analysis(self, analysis: SpotAnalysis) -> None:
        self._upsert("analyses", analysis.spot_id, analysis.model_dump_json())

    def analysis(self, spot_id: int) -> SpotAnalysis | None:
        rows = self._all("SELECT body FROM analyses WHERE spot_id = ?", (spot_id,))
        return SpotAnalysis.model_validate_json(rows[0]["body"]) if rows else None

    def save_assessment(self, spot_id: int, final: FinalAssessment) -> None:
        self._upsert("assessments", spot_id, final.model_dump_json())

    def assessment(self, spot_id: int) -> FinalAssessment | None:
        rows = self._all("SELECT body FROM assessments WHERE spot_id = ?", (spot_id,))
        return FinalAssessment.model_validate_json(rows[0]["body"]) if rows else None

    def _upsert(self, table: str, spot_id: int, body: str) -> None:
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM spots WHERE id = ?", (spot_id,)).fetchone():
                self.db.execute(
                    f"INSERT INTO {table} (spot_id, body) VALUES (?, ?)"
                    " ON CONFLICT(spot_id) DO UPDATE SET body = excluded.body",
                    (spot_id, body),
                )

    # --- events ------------------------------------------------------------------------------

    def active_events(self, spot_id: int) -> list[ShiftDetected]:
        return self.events(spot_id=spot_id, status="active")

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
                if not self.db.execute(
                    "SELECT 1 FROM spots WHERE id = ?", (event.spot_id,)
                ).fetchone():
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
