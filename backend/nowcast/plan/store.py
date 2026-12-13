"""The plan's own tables, kept on the shared SQLite connection."""

from ..store import Store
from .models import PlanAlert, PlanStop, StopInput

TABLES = """
CREATE TABLE IF NOT EXISTS plan_stops (
    id INTEGER PRIMARY KEY, city_id INTEGER NOT NULL REFERENCES cities(id) ON DELETE CASCADE,
    date TEXT NOT NULL, time TEXT NOT NULL, label TEXT NOT NULL, spot_id INTEGER,
    place TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
    stay_minutes INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS plan_stops_by_day ON plan_stops (city_id, date);
CREATE TABLE IF NOT EXISTS plan_window_state (
    key TEXT PRIMARY KEY, wet INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_alerts (
    id INTEGER PRIMARY KEY, created_at INTEGER NOT NULL, dismissed INTEGER NOT NULL DEFAULT 0,
    body TEXT NOT NULL
);
"""
KEEP_STATE_SECONDS = 2 * 86400


class PlanStore:
    def __init__(self, store: Store):
        self.store = store
        store.create_tables(TABLES)

    def stops(self, city_id: int, date: str) -> list[PlanStop]:
        rows = self.store.query(
            "SELECT * FROM plan_stops WHERE city_id = ? AND date = ? ORDER BY time, id",
            (city_id, date),
        )
        return [PlanStop(**dict(r)) for r in rows]

    def stop(self, stop_id: int) -> PlanStop | None:
        rows = self.store.query("SELECT * FROM plan_stops WHERE id = ?", (stop_id,))
        return PlanStop(**dict(rows[0])) if rows else None

    def save_stop(
        self,
        city_id: int,
        date: str,
        data: StopInput,
        place: str,
        lat: float,
        lon: float,
        stop_id: int | None = None,
    ) -> PlanStop:
        values = (
            date,
            data.time,
            data.label.strip(),
            data.spot_id,
            place,
            lat,
            lon,
            data.stay_minutes,
        )
        if stop_id is None:
            stop_id = self.store.execute(
                "INSERT INTO plan_stops (date, time, label, spot_id, place, latitude, longitude,"
                " stay_minutes, city_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, city_id),
            ).lastrowid
        else:
            self.store.execute(
                "UPDATE plan_stops SET date = ?, time = ?, label = ?, spot_id = ?, place = ?,"
                " latitude = ?, longitude = ?, stay_minutes = ? WHERE id = ?",
                (*values, stop_id),
            )
        return self.stop(stop_id)

    def delete_stop(self, stop_id: int) -> bool:
        return self.store.execute("DELETE FROM plan_stops WHERE id = ?", (stop_id,)).rowcount > 0

    # --- dry/wet memory per window -----------------------------------------------------------

    def was_wet(self, key: str) -> bool | None:
        rows = self.store.query("SELECT wet FROM plan_window_state WHERE key = ?", (key,))
        return bool(rows[0]["wet"]) if rows else None

    def remember(self, key: str, wet: bool, now: int) -> None:
        self.store.execute(
            "INSERT INTO plan_window_state (key, wet, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET wet = excluded.wet, updated_at = excluded.updated_at",
            (key, int(wet), now),
        )

    def forget_old(self, now: int) -> None:
        self.store.execute(
            "DELETE FROM plan_window_state WHERE updated_at < ?", (now - KEEP_STATE_SECONDS,)
        )

    # --- alerts ------------------------------------------------------------------------------

    def add_alert(self, alert: PlanAlert) -> PlanAlert:
        new_id = self.store.execute(
            "INSERT INTO plan_alerts (created_at, body) VALUES (?, '')", (alert.created_at,)
        ).lastrowid
        alert = alert.model_copy(update={"id": new_id})
        self.store.execute(
            "UPDATE plan_alerts SET body = ? WHERE id = ?", (alert.model_dump_json(), new_id)
        )
        return alert

    def alerts(self, include_dismissed: bool = False, limit: int = 20) -> list[PlanAlert]:
        where = "" if include_dismissed else "WHERE dismissed = 0"
        rows = self.store.query(
            f"SELECT id, dismissed, body FROM plan_alerts {where} ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [
            PlanAlert.model_validate_json(r["body"]).model_copy(
                update={"id": r["id"], "dismissed": bool(r["dismissed"])}
            )
            for r in rows
        ]

    def dismiss(self, alert_id: int) -> bool:
        return (
            self.store.execute(
                "UPDATE plan_alerts SET dismissed = 1 WHERE id = ?", (alert_id,)
            ).rowcount
            > 0
        )
