# Coordination board

Each side edits only its own section. Update it before every push. Read the whole file at the
start of every session. Date every entry (YYYY-MM-DD) and delete entries once they no longer
apply. The rules are in `CLAUDE.md`.

---

## Nowcast, directions and geopositional data (Fan-07)

### Working on now
- 2026-12-13: Branch `nowcast/movement-plan-ui`: the Daily Movement Plan with live alerts, and
  the four-panel page. Pull request open, not merged yet.

### Changed recently (things the other side may use)
- 2026-12-13, on that branch:
  - **Live updates for any feature:** `backend/nowcast/plan/hub.py` (`Hub.publish(event, data)`)
    pushes events to open pages over `/api/alerts/stream`, and `NowcastService.listeners` runs
    async callbacks after every refresh. Distress signals can reuse both.
  - **Feature tables:** `Store.execute`, `Store.query` and `Store.create_tables` exist for
    feature modules that keep their own tables (see `plan/store.py`).
  - **Additions to shared types:** `City.timezone`, `SpotAnalysis.hourly_risk`, and `shifts`
    and `hourly_risk` on `/api/overview` rows.
  - **Page shell:** `frontend/js/notify.js` handles browser notifications and the chime. The
    page is now four panels in `index.html`, and new panels mount the same way
    (`data-view` + a view in `js/views/`).

### Heads-up / possible conflicts
- 2026-12-13: **Breaking for styles.** The design tokens in `tokens.css` were renamed to
  semantic names (`--bg-primary`, `--surface-card`, `--text-primary`, `--accent-alert`,
  `--status-green/amber/red`, …). `styles/components.css` was rewritten and
  `styles/panels.css` added. Any styling started against the old names (`--color-*`) needs the
  new ones. `test_frontend_rules.py` now fails on raw colours outside `tokens.css`, inline
  styles, or `fetch` outside `api.js`.
- 2026-12-13: `POST /api/refresh` now waits for the refresh to finish and returns
  `{"last_refresh": …}`, instead of returning 202 at once.
- Planned next on this side: directions and routes in `backend/nowcast/routing/`, and possibly
  a daily-cycle correction to the pressure check in `engine/`.

---

## Disaster distress signals (Collaborator)

### Working on now
- _(nothing yet)_

### Changed recently (things the other side may use)
- _(nothing yet)_

### Heads-up / possible conflicts
- _(nothing yet)_
