# Coordination board

Each side edits only its own section. Update it before every push. Read the whole file at the
start of every session. Date every entry (YYYY-MM-DD) and delete entries once they no longer
apply. The rules are in `CLAUDE.md`.

---

## Nowcast, directions and geopositional data (Fan-07)

### Working on now
- 2026-12-13: Nothing in progress. The foundation, engine and local-model pipeline are merged
  to `main`.

### Changed recently (things the other side may use)
- 2026-12-13: Every shared file now exists as described in `README.md`. Shared types worth
  reusing:
  - `Spot`, `City` and `Reading` in `schema.py`.
  - The `Store` connection in `store.py`.
  - `distance_km` in `geo.py`.

### Heads-up / possible conflicts
- 2026-12-13: Planned next on this side:
  - Directions and routes, in a new `backend/nowcast/routing/` package.
  - A possible daily-cycle correction to the pressure check in `engine/`.

  Both are expected to *add* to `schema.py`, `main.py` and the map view. Nothing existing will be
  renamed.

---

## Disaster distress signals (Collaborator)

### Working on now
- _(nothing yet)_

### Changed recently (things the other side may use)
- _(nothing yet)_

### Heads-up / possible conflicts
- _(nothing yet)_
