# Nowcast: rules for every agent working here

Two people work on this repo at the same time, each with their own Claude agent:

| Area | Owner | Branch prefix | Owns |
|---|---|---|---|
| Nowcast, directions and geopositional data | Fan-07 | `nowcast/` | `backend/nowcast/{providers,engine,slm}/`, `aggregator.py`, `geo.py`, `backend/nowcast/routing/` (new), their tests, `frontend/js/views/{map,spot-list,spot-detail,city-picker}.js` |
| Disaster distress signals | Collaborator | `distress/` | `backend/nowcast/distress/` (new), `backend/tests/test_distress*.py`, `frontend/js/views/distress*.js`, `frontend/styles/distress.css` |

**Shared files.** Conflicts happen here. Read the rules below before touching any of them:
- `backend/nowcast/schema.py`, `store.py`, `main.py`, `service.py`, `config.py`
- `config/engine.toml`, `.env.example`, `pyproject.toml`, `uv.lock`
- `frontend/index.html`, `frontend/js/{main,api,format,dom,state}.js`
- `frontend/styles/{tokens,base,layout,components}.css`
- `README.md`, `CLAUDE.md`

## Every session

1. Run `git fetch && git pull --rebase` on your branch. Read `COORDINATION.md` in full before
   planning anything.
2. Work on a branch with your prefix. Never commit straight to `main`. Merge through a pull
   request after `uv run pytest` and `cd frontend && npm test` pass.
3. Before every push, update **your own section** of `COORDINATION.md`: what you are working on,
   what you changed that the other side uses, and any heads-up. Date each entry (YYYY-MM-DD).
   Never edit the other person's section. If something there is wrong or stale, add it to your
   own "Heads-up" list instead.
4. Before you finish, make sure nothing in your "Working on now" is out of date.

## Changing a shared file

- **Add, don't change.** Adding a new field, endpoint, table or token is safe. Renaming, removing
  or changing the meaning of an existing one breaks the other side. Do that only after writing it
  under "Heads-up" in `COORDINATION.md`, and say in the pull request who needs to adapt.
- **`schema.py`:** new models for a feature go in that feature's own package (for example
  `distress/schema.py`). Only types both sides use live in the shared file.
- **`store.py`:** each feature creates its own tables in its own module, with
  `CREATE TABLE IF NOT EXISTS` on the shared connection. Don't edit the shared `SCHEMA` string
  for a feature's tables.
- **`main.py`:** each feature exposes a FastAPI `APIRouter` from its own package. `main.py` gets
  one `app.include_router(...)` line per feature, under its own `/api/<feature>/` prefix.
- **Frontend:** each feature puts its own view files in `js/views/` and its own CSS file in
  `styles/`. `index.html` and `main.js` get only the lines that mount the view. Use `api.js` for
  every request, adding your functions under a comment with your feature's name. Use the tokens
  in `tokens.css` and never hard-code colours or sizes.
- **`uv.lock`:** if both sides add dependencies, don't hand-merge the lockfile. Take either
  version and run `uv lock`.

## Project essentials

- **Run the app:** `uv run nowcast`, then open http://localhost:8000.
- **Backend tests:** `uv run pytest`. They never use the network: mock HTTP with `respx`.
- **Page tests:** `cd frontend && npm test` (Node 20+).
- **Lint:** `uv run ruff check backend && uv run ruff format backend`.
- **Data flow:** providers → `Series`/`Reading` (`schema.py`) → `engine/analysis.py` →
  `slm/` (optional) → store → API → page. Times are UTC epoch seconds everywhere in the backend.
- **Design and plan:** `docs/superpowers/specs/` and `docs/superpowers/plans/`.
- **Secrets:** never commit `.env` or anything in `data/`. The repo is public.
