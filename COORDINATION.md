# Coordination board

Each side edits only its own section. Update it before every push. Read the whole file at the
start of every session. Date every entry (YYYY-MM-DD) and delete entries once they no longer
apply. The rules are in `CLAUDE.md`.

---

## Nowcast, directions and geopositional data (Fan-07)

### Working on now
- 2026-12-13: Branch `nowcast/route-steps-and-arrival`: stepping along routes, dragging between
  places for a route, an arrival message, the dot font across the weather screen, and asking for
  location when the page opens. Page only; no API changes.

### Changed recently (things the other side may use)
- 2026-12-13, on `nowcast/map-redesign`:
  - **Live updates for any feature:** `backend/nowcast/live.py` (`LiveUpdates.publish(data)`)
    tells every open page over `GET /api/live` that something changed; the page then reloads
    `/api/state`. `service.live.watched` is true while a page is open.
  - **Feature tables:** `Store.execute`, `Store.query` and `Store.create_tables` are kept for
    feature modules with their own tables (tested in `test_store.py`).
  - **Places:** `store.places()` returns `{id, name, role, lat, lon, timezone}`. `role` is
    `here` (the device), `home`, `work` or empty. Distress signals can use these to know where
    the user is and which places matter to them.
  - **Map:** `frontend/js/map/index.js` hides MapLibre (no key) and Google Maps (with
    `GOOGLE_MAPS_API_KEY`) behind one interface. Draw distress markers through it, not with a
    map library directly.
  - **Alerts:** `watcher.py` keeps one alert per subject (`place:3`, `trip:1`, `watch:2`) in the
    `alerts` table, with `/api/alerts/{id}/dismiss` and `/api/alerts/test`. A distress alert can
    use its own subject prefix (for example `distress:…`) to share the same banner and chime.

### Heads-up / possible conflicts
- 2026-12-13, branch `nowcast/routes-and-location`: routes take a `mode` (`drive`, `bicycle`,
  `walk`). `maps.route(stops, mode)` now returns a `Road` (`engine/journey.py`) instead of a list
  of legs. New: `POST /api/route/modes`, and `POST/PUT/DELETE /api/plan` for the movement plan,
  whose table lives in `routing/plan.py`. `/api/state` gains `plan`, and trips gain `mode` and
  `at_stops`. The database is now version 3 (trips got a `mode` column; old trips go by car).
  `/api/config` gains `https_port`. `row()` in `components/parts.js` takes an optional `onRemove`.
- 2026-12-13: The page now opens on a **weather home screen** (`js/views/weather.js`,
  `js/views/places.js`, `js/components/cards.js`, `styles/components/weather.css`,
  `styles/transitions.css`). The map is "map mode"; `main.js` switches between them with
  `body[data-mode]`. `views/home.js` became `views/explore.js`. New endpoint: `GET /api/days`
  (ten days and air quality for any point). Reverse lookups now also return `area`.
- 2026-12-13: The app now listens on the whole network by default (`NOWCAST_HOST=0.0.0.0`),
  and also serves HTTPS on port 8443 with a self-signed certificate it makes in `data/`
  (or `NOWCAST_CERT` and `NOWCAST_KEY`). There are no accounts, so any
  endpoint you add is reachable by anyone on the same Wi-Fi.
- 2026-12-13: **Breaking, on `nowcast/map-redesign`.** Shared files were rewritten:
  - `store.py`: the cities, spots and plan tables are gone. Places, trips, watches and alerts
    replace them. An old database is backed up to `data/nowcast.before-upgrade.db` and
    upgraded on start.
  - `main.py`: removed `/api/cities*`, `/api/city`, `/api/spots*`, `/api/overview`,
    `/api/plan*` and `/api/alerts/stream`. New: `/api/config`, `/api/state`, `/api/search`,
    `/api/reverse`, `/api/forecast`, `/api/here`, `/api/places`, `/api/route`, `/api/trips`,
    `/api/watches`, `/api/alerts/*`, `/api/rain/*`, `/api/live`.
  - `schema.py`: `City`, `CityChoice` and `PinRequest` are gone; `Spot` is now only
    `{id, latitude, longitude}`. `Reading` gained cloud cover, humidity, feels-like, UV, wind
    direction and is_day.
  - Frontend: everything under `js/` and `styles/` is new. Tokens are renamed again (`--ground`,
    `--surface`, `--ink`, `--weather-*`, …); see `frontend/STYLING.md`. The `views/` file names
    in `CLAUDE.md`'s ownership table are out of date: this side now owns `js/views/*`,
    `js/map/*` and `js/components/*` except files named `distress*`.
  - Anything started against the old city or plan endpoints needs to move to places.
- Planned next on this side: possibly a daily-cycle correction to the pressure check in
  `engine/`.

---

## Disaster distress signals (Collaborator)

### Working on now
- _(nothing yet)_

### Changed recently (things the other side may use)
- _(nothing yet)_

### Heads-up / possible conflicts
- _(nothing yet)_
