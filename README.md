# Nowcast

Hyper-local weather for the next 0–4 hours, run on your own computer. Nowcast follows several spots
across a city at once and compares forecast models and weather services side by side. A
deterministic engine measures sudden changes and disagreements between sources, and local language
models (through Ollama) add a second opinion without ever doing the maths themselves.

## Run

```sh
uv run nowcast          # then open http://localhost:8000
uv run pytest           # backend tests, no network needed
cd frontend && npm test # page logic tests (Node 20+)
```

Search for a city. Five spots are created for it (Center, plus North, South, East and West
6 km out), and you can click the map to pin more. You can switch to another city at any time.
Your cities, pins and the latest results are kept in `data/nowcast.db`.

## Configuration

Everything is optional. Copy `.env.example` to `.env` to change:

| Setting | Default | |
|---|---|---|
| `WEATHERAPI_KEY`, `OPENWEATHERMAP_KEY` | empty | Adds that service as a source. Left empty, it is skipped. |
| `OPEN_METEO_MODELS` | `ecmwf_ifs025,gfs_seamless,icon_seamless` | Open-Meteo models to compare. |
| `POLL_MINUTES` | `10` | How often every source is fetched. |
| `SPOT_OFFSET_KM` | `6` | Distance of the generated spots from the centre. |
| `OLLAMA_MODELS` | `qwen3:4b,llama3.2:3b,phi4-mini,gemma3:4b` | `name=weight` gives a model's vote more weight. Leave empty to turn models off. |
| `OLLAMA_URL`, `OLLAMA_TIMEOUT_SECONDS` | `http://localhost:11434`, `90` | |

Every engine threshold is in `config/engine.toml`. Restart after changing either file.

## How it works

Every 10 minutes, and straight away when you change city or pin a spot:

1. **Ingestion** (`aggregator.py`, `providers/`). Every source is asked at once. Open-Meteo is
   fetched once per refresh, covering all spots and models, with hourly data and 15-minute data
   where it exists. WeatherAPI and OpenWeatherMap are fetched for each spot. Everything is
   converted into one shape (`schema.py`: `Series` of `Reading`s, with source and model on each).
   A failing source's last good data is used for up to 3 hours.
2. **Engine** (`engine/`), for each spot:
   - **`deltas.py`** computes exact 1 h and 2 h changes for pressure, rain, rain chance, gusts
     and CAPE, for each source and each of the next 4 hours. A missing value gives no change; it
     is never filled in.
   - **`consensus.py`** scores agreement between sources from 0 to 100 for each hour.
     `consensus_score` is the weakest hour. It also lists conflicts in plain words, e.g.
     *"ICON (80%) and WeatherAPI (75%) show a high chance of convective rain in 110 min; GFS (5%)
     stays low."*
   - **`events.py`** emits `ShiftDetected` events and follows each one across refreshes until it
     has passed or cleared.
   - **`rules.py`** gives the deterministic advisory.
3. **Local models** (`slm/`):
   - The engine's figures go to every configured model in parallel, and each must answer in a
     fixed JSON shape.
   - A weighted vote combines the answers and leans towards caution: a level wins once models
     holding a third of the weight vote for it or higher.
   - The result is never below the rules' level, and the rain chance stays within the range the
     sources give.
   - Answers that don't fit the shape are dropped. If Ollama is down or every model fails, the
     rules result stands, so alerts keep working.
   - Spots where a new event just fired are handled first.

4. **Movement plan** (`plan/`). Each day's stops, in the city's own time zone, become windows:
   a window for each stay and a transit leg between consecutive stops. Each window is matched to
   the nearest tracked spot. After every refresh and every model result, windows in the next
   4 hours are checked against the per-hour rules and the model ensemble:
   - A window that is already wet the first time it's checked raises a *scheduled rain* alert.
   - A window that was dry and turns wet raises a *sudden shift* alert.
   - Each window alerts once per wet spell.
   - Alerts reach open pages instantly over Server-Sent Events (`/api/alerts/stream`), as a
     browser notification, a banner and an optional chime.
   - **Simulate Sudden Rain Shift** marks the next window wet for 15 minutes (or until a
     restart) and runs the same path.

Alerts need the page open, though a background tab is fine. The API is documented at `/docs`
while the app runs.

## Frontend

One screen with four panels:
- **Top bar:** city switcher, a status pill for each local model, last poll, Force Refresh,
  Simulate, notifications and chime.
- **City & spot grid:** a map for pinning, and a card per spot with the next four hours and the
  source agreement.
- **AI consensus feed:** the final nowcast, the rules and each model's answer side by side.
- **Movement plan timeline.**

The page is plain HTML, CSS and ES modules, with no build step. It's built so a visual
overhaul can restyle it without touching the logic:
- **`styles/tokens.css`** holds every colour, size, font and shadow as a semantic variable
  (`--bg-primary`, `--surface-card`, `--text-primary`, `--accent-alert`, `--status-red`, …).
- **`layout.css`** places the panels, **`components.css`** has the shared pieces (cards,
  badges, pills) and **`panels.css`** has each panel's own rules. These use `var(--…)` only.
- **The markup** comes from `js/dom.js`, which never sets inline styles or parses HTML.
- **`js/api.js`** is the only file that talks to the server, **`js/format.js`** holds the
  pure display logic, and **`js/views/`** has one file per panel.
- **`backend/tests/test_frontend_rules.py`** fails if any of these rules is broken.

The map uses Leaflet (vendored in `frontend/vendor`) with OpenStreetMap tiles. Leaflet positions
its own map layers with inline styles; that is inside the library and not part of our markup.
Please keep the map credit visible.
