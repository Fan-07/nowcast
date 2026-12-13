# Nowcast

Weather for your places and the roads between them, with a map underneath. Runs on your own computer.

**Climate theme area:** Weather. Nowcast is a hyper-local weather nowcast for the next few hours:
it compares several forecasts for each place and along each route, and warns you before the weather turns.

## Team

**Team number:** 17

| Member | Role |
|---|---|
| Nirbhaya Shiwakoti | Leader |
| Sugyan Dhakal | Researcher |
| Prabhav Kuikel | Coder |
| Tanushree Oli | Presenter |

Repository: https://github.com/Fan-07/nowcast

## Sources and services used

Everything below is called from the code in `backend/nowcast/providers/`, `backend/nowcast/slm/`
and `frontend/js/map/`. Services marked *optional* are used only when their key or setting is present.

**Weather data**

| Source | Used for | Where in the code |
|---|---|---|
| [Open-Meteo](https://open-meteo.com) Forecast API | Hourly forecast from several models (ECMWF IFS, GFS, ICON by default), ten days, sunrise and sunset. No key. | `providers/open_meteo.py` |
| Open-Meteo Air Quality API | Current US AQI. No key. | `providers/open_meteo.py` |
| [Google Maps Platform Weather API](https://developers.google.com/maps/documentation/weather) (*optional*) | Current conditions, hourly and minute forecasts, and `GLOBAL_PRECIPITATION` rain map tiles. | `providers/google.py` |
| [WeatherAPI.com](https://www.weatherapi.com) (*optional*, `WEATHERAPI_KEY`) | An extra forecast source. | `providers/weatherapi.py` |
| [OpenWeatherMap](https://openweathermap.org) (*optional*, `OPENWEATHERMAP_KEY`) | Current weather and 5-day forecast as an extra source. | `providers/openweathermap.py` |

**Maps, search and routing**

| Source | Used for | Where in the code |
|---|---|---|
| [Google Maps JavaScript API](https://developers.google.com/maps/documentation/javascript) (*optional*) | The map, when `GOOGLE_MAPS_BROWSER_KEY` is set. | `frontend/js/map/google.js` |
| Google Places API (New) (*optional*) | Place search and autocomplete. | `providers/google.py` |
| Google Geocoding API (*optional*) | Naming the place under the pin. | `providers/google.py` |
| Google Routes API (*optional*) | Car, bike and walking routes, with live traffic by car. | `providers/google.py` |
| [MapLibre GL JS](https://maplibre.org) (bundled in `frontend/vendor/maplibre`) | The map when there is no Google key. | `frontend/js/map/open.js` |
| [OpenFreeMap](https://openfreemap.org) | Vector map tiles and map fonts for MapLibre, from OpenStreetMap data. | `frontend/js/map/open-style.js` |
| [Photon](https://photon.komoot.io) by Komoot | Place search and reverse lookup without a key. | `providers/open_maps.py` |
| [OSRM](https://project-osrm.org) public demo server | Car routes without a key. | `providers/open_maps.py` |
| [FOSSGIS OSRM servers](https://routing.openstreetmap.de) | Bike and walking routes without a key. | `providers/open_maps.py` |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | The map data behind OpenFreeMap, Photon and OSRM. | |

**AI models (local agents)**

| Source | Used for | Where in the code |
|---|---|---|
| [Ollama](https://ollama.com), run locally | Serves the small language models below; nothing leaves your computer. | `slm/client.py` |
| Qwen3 4B, Llama 3.2 3B, Phi-4-mini, Gemma 3 4B | An ensemble that each reads the forecast facts and votes on rain per hour; the weighted votes can tip an undecided hour towards rain. Set in `OLLAMA_MODELS`. | `slm/ensemble.py`, `slm/pipeline.py` |

The code itself was written with the help of Claude Code (Anthropic) agents; see `CLAUDE.md`.

**Software and fonts**

- Backend: Python 3.12, [FastAPI](https://fastapi.tiangolo.com), Uvicorn, HTTPX, Pydantic,
  python-dotenv, SQLite; tests with pytest, pytest-asyncio and respx; [uv](https://docs.astral.sh/uv/)
  and Ruff for tooling.
- Frontend: plain JavaScript modules and CSS, no framework; page tests with Node's built-in test runner.
- Fonts (SIL Open Font License, in `frontend/fonts/`): Doto, Google Sans Flex, JetBrains Mono.
- HTTPS for phones: a self-signed certificate made with OpenSSL.

## Run

```sh
uv run nowcast          # then open http://localhost:8000
uv run pytest           # tests (no network needed; page logic is tested too if Node is installed)
cd frontend && npm test # page logic only (Node 20+)
```

On Windows, install uv first (`winget install --id=astral-sh.uv -e`), reopen PowerShell, then use the
same commands from the project folder. When copying the folder to another computer, leave out `.venv`
(rebuilt automatically), `.env` (your keys) and the contents of `data` (your places and trips).

A database from an older version is upgraded on first start, after a copy is saved next to it as
`nowcast.before-upgrade.db`. Each city's centre and your pins become places. The other generated spots and
the old day plans are not carried over.

## On your phone

Any device on the same Wi-Fi can open the app. On start it prints the address, for example
`https://192.168.1.20:8443`. The first time, the browser warns about the certificate: choose to
continue. HTTPS is what lets a phone share its location and show notifications.

The certificate is self-signed, made by `openssl` in `data/` for this computer's current address,
and made again when that address changes. Without `openssl` (often the case on Windows) only plain
`http` on port 8000 is served: the page works, but phones can't share location or show
notifications. To use your own certificate, set `NOWCAST_CERT` and `NOWCAST_KEY`.

There are no accounts: anyone on your network can see and change your places. On shared Wi-Fi, set
`NOWCAST_HOST=127.0.0.1` to keep it to this computer. With a Google key, also allow the network
address on the browser key's referrer list.

## Google Maps

The app runs with no key, on open map data. With one, Google supplies the map, search, roads, live
traffic, rain imagery and an extra forecast.

1. In Google Cloud, create a project with billing on. Enable Maps JavaScript, Places (New), Geocoding,
   Routes and Weather.
2. Copy `.env.example` to `.env` and set `GOOGLE_MAPS_API_KEY`.
3. Set `GOOGLE_MAPS_BROWSER_KEY` to a second key, restricted to the Maps JavaScript API and
   `http://localhost:8000`. The map needs a key the browser can see; this keeps the first one private.
4. Restart.

Google charges for use beyond its free allowance, so set a budget alert. Forecasts refresh only while a
page is open. Google has no minute forecast or rain imagery for Japan and South Korea.

| | Without a key | With a key |
|---|---|---|
| Map | OpenFreeMap | Google |
| Search and place names | Photon | Google |
| Roads | OSRM servers: the public demo for cars, FOSSGIS for bikes and walking; no traffic | Google, with traffic by car |
| Forecast | Open-Meteo | Google and Open-Meteo |
| Ten days, sunrise, air quality | Open-Meteo | Open-Meteo |
| Rain imagery | none | around your places and along the route |

The places you search for, and your location if you allow it, go to the services in the column you use.

## Using it

- The **home screen** shows one place: now, the hours ahead, ten days, chance of rain, trips and readings.
  It follows your location unless you pick another under the list icon, where you can also search.
- **Map Mode**, or the map icon, opens the map. The weather icon there brings you back.
- **Where to?**, on the map, finds a place. Moving the map renames the pin as you go. The star saves it.
- **Drag along the dots** to move through time. On a place that is the next 24 hours; on a route it is
  when you leave, and the road takes the colour of the weather you would meet.
- **Car, Cycle, Walk** sit above every route, each with its time, distance and the weather on the way.
  The other two show faintly on the map. With a Google key, the car route also shows slow and jammed
  stretches; tap a marker for the road and the delay.
- **Start** begins a **movement plan**: every stop shows when you get there and its weather then, an X
  takes a stop out, and **End Movement Plan** stops it. It stays on after a reload until you end it.
- **Save trip** repeats a route on chosen days, by car, bike or on foot, and warns you up to 4 hours
  before you leave. Saved trips and places show their weather, and an X deletes one.
- **Your location** is asked for when the page opens and with the location button, then followed while
  the page is open. Until this visit finds you, the place shown is labelled "Last known location". If location is blocked, it says how to allow it and shows your last place instead. Phones need
  the https address for this.
- **Alert me** watches a place during hours you choose.
- **Drag from one place to another** on the map for the route between them. Your own dot counts too.
- **The arrows under a route** move the map along it, one direction at a time; the X shows all of it.
- **Directions**, in a movement plan, gives turn-by-turn near the start of the route. Its arrows step
  through it anywhere; **Follow me** goes back to following you. Arriving says so.

Alerts need the page open; a background tab is fine. **Send a test alert**, under the bell, checks that
they reach you.

## How it works

Every 10 minutes while a page is open, for each saved place and your location:

1. `aggregator.py` asks every source in `providers/` at once and puts the answers in one shape
   (`schema.py`). A failed source's last good data is kept for up to 3 hours.
2. `engine/` measures changes and agreement between sources. `outlook.py` blends them into one forecast
   per hour and `headline.py` turns that into the sentence you read.
3. `slm/` asks local models for a second opinion. They can tip an undecided hour towards rain, never away from it.
   Without Ollama this step is skipped.
4. `watcher.py` raises an alert when a place, trip or chosen window turns bad. It speaks once, and again
   only if the weather clears and then turns.

For a route, `engine/journey.py` picks points along the road, works out when you reach each one, and
reads the forecast for that place and time.

Thresholds live in `config/engine.toml`, other settings in `.env`. Restart after changing either.

## Settings

Everything is optional. Copy `.env.example` to `.env` to change:

| Setting | Default | |
|---|---|---|
| `GOOGLE_MAPS_API_KEY`, `GOOGLE_MAPS_BROWSER_KEY` | empty | See above. |
| `WEATHERAPI_KEY`, `OPENWEATHERMAP_KEY` | empty | Adds that service as a source. |
| `OPEN_METEO_MODELS` | `ecmwf_ifs025,gfs_seamless,icon_seamless` | Open-Meteo models to compare. |
| `POLL_MINUTES` | `10` | How often every source is fetched while a page is open. |
| `MAX_PLACES` | `12` | How many places you can save. |
| `NOWCAST_HOST`, `NOWCAST_PORT` | `0.0.0.0`, `8000` | Where it listens. `127.0.0.1` keeps it to this computer. |
| `NOWCAST_HTTPS_PORT` | `8443` | HTTPS for phones (see above). `0` turns it off. |
| `NOWCAST_CERT`, `NOWCAST_KEY` | empty | Your own certificate instead of the self-signed one. |
| `PHOTON_URL`, `OSRM_URL` | the public servers | Search and car roads without a key. |
| `OSRM_BIKE_URL`, `OSRM_FOOT_URL` | the FOSSGIS servers | Bike and walking routes without a key. |
| `OLLAMA_MODELS` | `qwen3:4b,llama3.2:3b,phi4-mini,gemma3:4b` | `name=weight` gives a model's vote more weight. Leave empty to turn models off. |
| `OLLAMA_URL`, `OLLAMA_TIMEOUT_SECONDS` | `http://localhost:11434`, `90` | |

## Local models

Install [Ollama](https://ollama.com), run `ollama pull <name>` for each model, and list them in
`OLLAMA_MODELS`. Any that pass `OLLAMA_TIMEOUT_SECONDS` are left out of that round.

## Code

In `frontend/js`, `views/` holds one file per panel, `map/` hides the two map engines behind one
interface, and only `api.js` talks to the server. To change the look, see `frontend/STYLING.md`.
The weeather screen and the map are two modes of one page; `main.js` switches between them.
API docs are at `/docs` while the app runs; `/api/status` shows each source and model for
debugging (the page never does). Two people work on this repo: read `CLAUDE.md` first.

The small credit on the map is required by the map data licences. Please leave it in place.
