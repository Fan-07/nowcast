"""The active movement plan: at most one, kept until you end it, so a reload picks it up again."""

import json

from ..store import Store

TABLES = """
CREATE TABLE IF NOT EXISTS movement_plan (
    id INTEGER PRIMARY KEY CHECK (id = 1), name TEXT NOT NULL, stops TEXT NOT NULL,
    mode TEXT NOT NULL, started_at INTEGER NOT NULL
);
"""


class Plans:
    def __init__(self, store: Store):
        self.store = store
        store.create_tables(TABLES)

    def get(self) -> dict | None:
        rows = self.store.query("SELECT * FROM movement_plan WHERE id = 1")
        return dict(rows[0]) | {"stops": json.loads(rows[0]["stops"])} if rows else None

    def start(self, name: str, stops: list[dict], mode: str, now: int) -> dict:
        self.store.execute(
            "INSERT OR REPLACE INTO movement_plan (id, name, stops, mode, started_at)"
            " VALUES (1, ?, ?, ?, ?)",
            (name, json.dumps(stops), mode, now),
        )
        return self.get()

    def change(self, stops: list[dict]) -> dict | None:
        self.store.execute("UPDATE movement_plan SET stops = ? WHERE id = 1", (json.dumps(stops),))
        return self.get()

    def end(self) -> None:
        self.store.execute("DELETE FROM movement_plan")
