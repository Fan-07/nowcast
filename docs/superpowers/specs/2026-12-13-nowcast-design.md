# Nowcast: design

## Intent

A local web app for hyper-local weather nowcasting over the next 0–4 hours. It compares several
forecast models and services for a handful of spots across one city, so small differences
between neighbourhoods and sudden changes show up. A deterministic engine does all of the
maths. Local language models give a second opinion on top of the engine's figures and never
compute them themselves. The UI is kept deliberately plain and fully decoupled from the logic,
so that a custom design system can be applied later.

## Goals

1. **Foundation.** Pick or switch a city at any time. Five spots are generated for it (Center,
   North, South, East, West) and the user can drop custom pins. Current, 15-minute (where
   available) and hourly data is fetched for every spot from every source and normalised into
   one schema with source and model attribution. Polling runs in the background every 10 minutes.
2. **Engine.** Per-spot 1 h and 2 h deltas, flagging rapid changes. A cross-source and
   cross-model `consensus_score` (0–100) with exact, worded conflicts. Structured
   `ShiftDetected` events for threshold crossings in the next 1–4 hours.
3. **Local models.** Every configured Ollama model gets the normalised payload and the deltas
   in parallel and must return a strict JSON assessment. A weighted, safety-leaning ensemble
   combines the answers. When Ollama is unavailable or too slow, the deterministic rules are
   used instead.

## Non-goals

Accounts, cloud hosting, mobile apps, a polished visual design (that comes later, from the
user's own design system), and a long-range forecast beyond what the 4 h window needs.

## Anti-goals

- A language model doing arithmetic, or able to lower the risk the rules found.
- An alert path that depends on Ollama being up.
- Styling mixed into logic: any colour, size or font outside `tokens.css`.
- API keys committed to the repository, which is public.

## Approaches considered

- **Python FastAPI + vanilla HTML/CSS/JS (chosen).** One process, async HTTP fan-out to
  sources and models, pydantic for the canonical schema and for validating the models' JSON,
  and no frontend build step. Decoupling is achieved by module boundaries (`api.js` is the only
  file that talks to the server, `state.js`/`format.js` hold logic, `views/` hold rendering)
  plus design tokens.
- **Node/Express + React.** Isolated component styles come for free, but it adds a build
  toolchain and a second language for the numeric engine. Rejected: no benefit for a local tool.
- **FastAPI + React.** Same toolchain cost. Rejected for the same reason.

## Decided

- **Stack:** Python 3.12+, FastAPI, httpx, pydantic, SQLite (stdlib `sqlite3`), uv. Leaflet and
  OpenStreetMap tiles for the pin map, vendored. pytest with recorded fixtures, so no network
  is needed to run the tests.
- **City search:** Open-Meteo geocoding (keyless). Spots are generated at Center and 6 km
  N/S/E/W (configurable).
- **Sources:**
  - Open-Meteo with `ecmwf_ifs025`, `gfs_seamless` and `icon_seamless` (configurable), all
    eleven listed fields, `minutely_15` where the model provides it.
  - WeatherAPI and OpenWeatherMap, each enabled only when its key is present in `.env`.
- **Failure handling:** a failed source keeps its last good data for up to 3 hours.
- **Pressure:** surface pressure where given, otherwise sea-level pressure (WeatherAPI only
  gives sea level). Within one source the series is consistent, so its deltas stay valid.
- **Thresholds:** stored in `config/engine.toml`. Pressure ≤ −2 hPa/2 h, rain ≥ +1 mm/h per
  1 h, rain chance ≥ +30 pts per 2 h, gusts ≥ +20 km/h per 1 h, CAPE ≥ +500 J/kg per 2 h.
- **Consensus:** per hour, the mean pairwise difference of each component (rain chance, rain,
  gusts, 2 h pressure change, temperature) is converted to 0–100 against a "full disagreement"
  span and the components are averaged by weight. `consensus_score` is the weakest hour.
- **Conflicts:** listed when one source is at or above a "high" level while another is at or
  below a "low" level. They are worded like *"ICON (80%) and WeatherAPI (75%) show a high
  chance of convective rain in 90 min; GFS (5%) stays low."* "Convective" means the forecast
  shows showers or a WMO shower or thunder code.
- **Events:** one per spot and signal, listing the models that agree and those that don't.
  Stored in SQLite and reconciled each refresh: updated if the crossing is within 2 h of the
  previous one, otherwise marked `passed` or `cleared`.
- **Local models:**
  - **Config:** `OLLAMA_URL`, `OLLAMA_MODELS` (with an optional `=weight`, e.g.
    `qwen3:4b=1.5`) and `OLLAMA_TIMEOUT_SECONDS`.
  - **Request:** `/api/chat` with `format` set to the JSON schema, temperature 0. Answers are
    validated by pydantic and invalid answers are dropped.
  - **When it runs:** after every refresh for every spot. Spots with a new or changed event go
    to the front of the queue. The rules result is published immediately and the ensemble
    result replaces it when ready.
- **Ensemble:**
  - **Risk level:** the highest level that models holding at least one third of the total
    weight voted for, at that level or above. It is never below the rules' level.
  - **Rain chance:** the weighted median of the models' answers, clamped to the range the
    sources themselves give.
  - **ETA:** the earliest ETA among models at the final level, otherwise the rules' ETA.
  - **Wording:** the discrepancy note and summary come from the heaviest model that voted the
    final level, or from the rules if the floor decided.
  - **Fallback:** with no valid answers, the rules result is used with `method: "rules"`.

## Left to the builder

File layout within `backend/nowcast` and `frontend/`, the exact endpoint shapes, the SQLite
schema, and the frontend's look within the tokens.
