# Nowcast

**An Advanced Rain Avoidance System (ARAS).** Nowcast tells you if rain is coming in the next few
hours, where you are and on the road you're about to take, so you can leave at a better time or
take a better way. It runs on your own computer.

**Climate theme area:** Weather.

## Team

**Team number:** 17. Built for a hackathon.

| Member | Role |
|---|---|
| Nirbhaya Shiwakoti | Leader |
| Sugyan Dhakal | Researcher |
| Prabhav Kuikel | Coder |
| Tanushree Oli | Pitcher and presenter |

Repository: https://github.com/Fan-07/nowcast

---

## What it is, in plain words

You open Nowcast and see the weather where you are: now, every hour for the next day, and ten days
ahead. Tap **Map Mode** and you see a dark map with your places on it, each showing its weather.
Ask for a route, and the road itself changes colour to show the weather you'll meet **at the moment
you'll be there**, not just the weather at that place right now. If rain is about to hit, Nowcast
tells you before it does.

## Why it's not just a weather app glued to a map

A weather app tells you "rain at 5 PM in your city." A map tells you "the drive takes 40 minutes."
Neither tells you what you actually want to know: **"If I leave now, will I get wet on the way?"**

Nowcast answers that question. That's what we mean by ARAS, an Advanced Rain Avoidance System:

- **It follows your trip through time.** For a 40-minute drive, it checks the sky at minute 5 at
  one point on the road, minute 20 further on, minute 40 at your destination.
- **It lets you dodge rain by timing.** Drag along the dots under a route to try leaving later. The
  road recolours for each departure time. You pick the dry one.
- **It lets you dodge rain by choosing how you travel.** Car, Cycle and Walk sit side by side, each
  with its time and the weather you'd meet.
- **It doesn't trust one forecast.** It compares several independent forecasts and knows when
  they disagree, instead of pretending to be sure.
- **It speaks up first.** Saved places, saved trips and the plan you're on are watched, and you're
  told when they're about to turn bad.

What it does **not** do: it doesn't change your route by itself to go around rain. It shows you the
weather on each way and at each departure time, and you choose.

---

## Tutorials

### 1. See the weather where you are

1. Open the app. Your browser asks to share your location: say **Allow**.
2. That's it. The top of the screen shows your area, the sky now, and **Nowcast** in big dots.
   Scroll down for hourly, ten days, chance of rain and more.

Said no by accident? Press the **location button** (the target icon at the top). It explains how
to allow location in your browser. Until it finds you, the screen says **Last known location**.

### 2. Plan a route and start a movement plan

A movement plan is "the trip I'm on right now." Nowcast watches it until you end it.

1. Tap **Map Mode** (the pill under "Nowcast", or the map icon in the top left).
2. Tap **Where to?**, type a place, pick it from the list, then tap **See the weather here**.
3. Tap **Directions**. A route appears, starting from your location (or, if that isn't saved
   yet, your first saved place). Tap the start or any stop to change it.
4. Pick **Car**, **Cycle** or **Walk** at the top. Each shows its time, distance and weather.
5. Want stops on the way? Tap **+** to add one (up to 7 places in total). An **X** takes one out.
6. **Drag along the dots** to see what happens if you leave later. The road changes colour.
7. Want a look first? The **‹ ›** arrows under the route move along it, one turn at a time.
8. Tap **Start**. Your movement plan begins and turn-by-turn directions open.

Now, on the weather screen and in Map Mode, a **Movement plan** card shows every stop, the time
you'll reach it, and the weather there at that time. Tap **X** on a stop to drop it (the plan
updates right away). Tap **End Movement Plan** when you're done. Your saved places and trips stay.

When you reach the end, Nowcast congratulates you.

### 3. Drag to make a route

1. In **Map Mode**, save at least two places: find each one and tap the **star**. Your own dot
   counts as a place too.
2. Zoom out until both are on screen.
3. Press on one place's weather label, **drag** onto the other, and let go.
4. The route between them opens. Pick Car, Cycle or Walk, then tap **Start**.

### 4. Save a trip you take often

On any route, tap **Save trip**, give it a name, a time and the days you go. Nowcast checks that
road before every departure and warns you up to **4 hours** ahead if the weather turns.

### 5. Get alerts

- Tap the **bell**, then **Send a test alert**, to check alerts reach you. Turn on **Sound** there
  for a chime.
- On a place, tap **Alert me** to watch it during hours you choose (for example, 5 to 7 PM).
- Alerts work while the app is open in a tab, even in the background.

---

## How it keeps track of the weather

In plain words: every 10 minutes, while the app is open, Nowcast asks three big weather forecasts
what they expect for each of your places. It looks at how fast things are changing and whether the
forecasts agree. If rain is coming, it tells you.

The technical version, step by step, with the reason for each choice:

1. **Fetch** (`aggregator.py`, `providers/`). Every source is asked at once, for every saved place.
   From Open-Meteo we take the past 3 hours and the next 36, hour by hour, plus 15-minute steps for
   the next 6 hours. A source that fails keeps its last good answer for up to 3 hours
   (`max_age_hours`).
   *Why:* one outage shouldn't blank the screen. And every 10 minutes because the models behind the
   data update a few times a day at most; asking more often would only repeat the same numbers,
   while 10 minutes keeps "in 35 min" countdowns honest.
2. **Measure change** (`engine/deltas.py`). For each source and hour ahead: the exact change over
   1 and 2 hours in pressure, rain, rain chance, gusts and storm energy (CAPE). These changes
   raise a **ShiftDetected** event:
   - pressure falls 2 hPa in 2 hours,
   - rain rises 1 mm/h in an hour,
   - rain chance rises 30 points,
   - gusts rise 20 km/h,
   - CAPE rises 500 J/kg.

   *Why:* for a nowcast, the weather *turning* matters more than any single number. Every threshold
   is written in `config/engine.toml`, so anyone can check or change it.
3. **Measure agreement** (`engine/consensus.py`). A 0 to 100 agreement score per hour, weighted:
   rain chance 35, rain amount 25, gusts 15, pressure change 15, temperature 10. It also lists
   exact conflicts, such as one source at 50 % rain chance or more while another is at 20 % or less.
   *Why:* when forecasts disagree, the honest answer is "unsure," and the system should know it.
4. **Decide each hour** (`engine/outlook.py`). An hour counts as rainy if any of these is true:
   - at least half the sources show rain,
   - any one source shows it at warning strength (5 mm/h or more),
   - the local AI models side with the minority (see below).

   Numbers like temperature use the middle value (median) of the sources.
   *Why median:* one source that's way off can't drag the answer with it.
5. **Risk level** (`engine/rules.py`). Clear, watch, warning or severe, from fixed thresholds.
   For example, it's "watch" from 0.5 mm/h of rain, a 50 % chance, or 45 km/h gusts. This always
   works, with or without AI.
6. **Speak up** (`watcher.py`). One alert per place, trip, watch or movement plan. It's raised
   again only if things get worse, so you aren't nagged.

**On a route** (`engine/journey.py`): Nowcast takes every stop, plus points along the road at least
5 km apart (at most 10 between two stops). *Why 5 km:* the weather grid is about that coarse, so
closer points would just repeat each other. It works out when you'd reach each point and reads that
point's forecast **for that minute**. It does this for leaving now and every half hour for the next
12 hours: those are the dots you drag along.

---

## Every model that reads our data

There are two kinds of model here, and they're very different things.

- **Weather models** are physics simulations of the atmosphere, run on supercomputers by weather
  agencies. They are **not** AI. They produce the raw forecast numbers.
- **Language models (AI)** are small AI models that run on your own computer. They don't make
  weather. They read numbers our engine has already worked out and give a second opinion.

### Weather models (always on, no key needed, through Open-Meteo)

| Model | Made by | What it is | Why we use it |
|---|---|---|---|
| **ECMWF IFS** (`ecmwf_ifs025`) | European Centre for Medium-Range Weather Forecasts | Global physics model on a 0.25° grid (about 25 km) | Widely regarded as one of the most accurate global models |
| **GFS** (`gfs_seamless`) | NOAA, USA | Global physics model; Open-Meteo blends in finer US models where they exist | Built separately from ECMWF, so when they disagree it means something |
| **ICON** (`icon_seamless`) | DWD, Germany's weather service | Global physics model, with finer regional versions over Europe | A third independent view, so two can outvote one |

Three models from three different agencies means a mistake in one is likely to be caught by the
other two. Change the list with `OPEN_METEO_MODELS`. The ten-day forecast and the air-quality number
(US AQI) also come from Open-Meteo.

### Optional extra weather sources (only with your own key)

| Source | What it adds |
|---|---|
| Google Weather API (`GOOGLE_MAPS_API_KEY`) | Google's own forecast as one more vote, minute-by-minute rain, and rain imagery on the map |
| WeatherAPI.com (`WEATHERAPI_KEY`) | Another independent forecast |
| OpenWeatherMap (`OPENWEATHERMAP_KEY`) | Another forecast (in 3-hour steps) |

None of these keys were set on the computer we built and tested on.

### The local AI models: a small team of agents giving a second opinion

| Model | Made by | Size |
|---|---|---|
| **Qwen3 4B** (`qwen3:4b`) | Alibaba (Qwen team) | 4 billion parameters |
| **Llama 3.2 3B** (`llama3.2:3b`) | Meta | 3 billion |
| **Phi-4-mini** (`phi4-mini`) | Microsoft | 3.8 billion |
| **Gemma 3 4B** (`gemma3:4b`) | Google | 4 billion |

**What they do** (`slm/`): after each refresh, every model gets a short list of facts about each
saved place. Our engine has already worked these out:
- each source's hourly values,
- the biggest 1 and 2 hour changes, and any ShiftDetected events,
- the agreement score and the conflicts,
- the engine's own risk level.

All four are asked **at the same time**. Each must answer in strict JSON with:
- a risk level,
- the minutes until the weather changes,
- its own chance of rain,
- a note on where the sources disagree,
- a one-line summary.

**How their answers are combined** (`slm/ensemble.py`), and why:

- **They're told not to recalculate numbers**, only to reason over them. *Why:* small models are
  weak at arithmetic, and the engine has already done the maths exactly.
- **Temperature 0.** *Why:* the same question gets the same answer every time.
- **A cautious vote.** A risk level wins once models holding a third of the total vote say that level
  or worse. *Why:* missing a storm costs more than a needless warning.
- **Never below the rules.** The final level can't be lower than the engine's own rule-based level.
  *Why:* AI can add caution, but it can never take it away.
- **No made-up rain chances.** Their chance is held inside the range the real forecasts span.
- **Where you'd see it:** if the models think rain is likely (50 % or more, and not "clear"), an
  hour that only a minority of forecasts called wet is shown as wet. That's the only way they
  change what you see.
- **Places only.** Routes and trips use the forecasts and the engine, not the AI.
- **Slow models are left out.** Any model that takes over 90 seconds sits out that round. If none
  answer, or Ollama isn't installed, the rule-based answer is used. **Nothing breaks without AI.**

**Honest status:** Ollama was **not installed** on the computer we built and demoed on. So in our
demo, every alert came from the rule-based engine and the three weather models, not from the local
AI. The AI code is built and tested against simulated model answers. Turning it on means
installing Ollama and downloading the models (see [Local models](#local-models)).

### Routes, search and maps (not AI)

- **Routes:** Google Routes API with a key (traffic-aware by car). Without one, the OSRM routing
  engine: the public demo server for cars, and the FOSSGIS servers for bikes and walking.
- **Search and place names:** Google with a key; Photon (by Komoot) without.
- **Map:** Google with a key; MapLibre with OpenFreeMap tiles without.

---

## What runs on your computer, and what goes out

**On your computer:**
- the whole app (a Python server),
- its database (SQLite, in `data/`),
- every calculation in the engine,
- the alerts,
- the AI models, if you install them. Ollama runs them on your own machine; no AI request leaves
  your computer.

There's no account and no tracking.

**What goes out**, and only to fetch what you asked for:

| Goes to | What it gets | Why |
|---|---|---|
| Open-Meteo | Coordinates of your places and of points along your routes | To get their forecasts |
| Photon or Google | What you type in search; coordinates to name | To find and name places |
| OSRM servers or Google | The start, stops and end of a route | To find the road |
| OpenFreeMap or Google | The part of the map you're looking at | To draw the map |

Your device's location goes only to your own Nowcast server, which then asks the services above
about that spot. Requests carry a generic name ("Nowcast/0.1"), never your name or email.

---

## Benefits and honest limits

**Good at:**
- Telling you whether to leave now or wait, and which way to travel, to stay dry.
- Being honest when forecasts disagree, instead of quietly picking one.
- Working with no keys and no accounts, for free.
- Keeping your places and trips on your own machine.

**Limits you should know:**
- **"Hyper-local" has a floor.** Outside Europe and the US, the weather models see the world in
  squares roughly 10 to 25 km wide. Two streets apart may get the same forecast.
- **It's a forecast, not a promise.** Sudden storms can form faster than any model updates.
- **Without a Google key:** no rain imagery and no live traffic. You see forecast rain, not
  radar-style rain on the map.
- **Traffic only shows slow and jammed stretches.** Google doesn't give apps roadblocks, roadworks or
  accidents, so Nowcast doesn't show them.
- **Alerts need the app open** (a background tab is fine). It's a website on your computer, not a
  phone app that runs while closed.
- **Phones need the https address** to share location. The certificate is self-signed, so the
  browser warns once.
- **The free routing servers are shared demos.** They can be slow or busy, and aren't meant for
  heavy use.
- **Anyone on your Wi-Fi can open it.** There are no accounts. On shared Wi-Fi, keep it to your own
  computer (see [On your phone](#on-your-phone)).

---

## How this was built

We want to be completely clear about who and what made this.

- **The team decided what to build.** Nirbhaya led, Sugyan researched, Tanushree pitched and
  presented. Prabhav was the coder: he wrote the requests, ran the AI coding sessions, tested the
  app, and the changes went in through pull requests on his GitHub account.
- **Google Gemini (free version)**, by the team's own account, turned their loose, creatively
  written ideas into clear, structured requests, which were then given to Claude. Gemini didn't
  write the code, and its output isn't stored in this repository.
- **Claude Opus 5.5** (Anthropic's AI model), working in **Claude Code**, wrote the code: the Python
  server, the weather engine, the AI pipeline, the web page, the tests and most of this documentation.
  Every Claude session on record for this project ran on Claude Opus 5.5, and its commits are marked
  `Co-Authored-By: Claude Opus 5.5`. It worked like this:
  - It read the existing code first.
  - It wrote automated tests (151 server tests and 18 page tests at the time of writing). They use
    simulated weather and map services, so they need no internet.
  - It ran the tests, and checked the real page in a test browser (Firefox, driven by Playwright) at
    phone and desktop sizes, with screenshots.
  - It delivered every change as a pull request on GitHub.
- **People also edited this repository directly.** Nirbhaya added the team and sources sections to
  this README.
- **It wasn't flawless.** Claude made mistakes along the way, such as a browser test that overwrote a
  saved location in the running app. They were found, owned up to and fixed. The full history is in
  the git log.

While you use the app, no AI runs except the optional local models described above.

---

## Sources and services used

Everything below is called from the code in `backend/nowcast/providers/`, `backend/nowcast/slm/`
and `frontend/js/map/`. Services marked *optional* are used only when their key or setting is set.

**Weather data**

| Source | Used for | Where in the code |
|---|---|---|
| [Open-Meteo](https://open-meteo.com) Forecast API | Hourly and 15-minute forecast from ECMWF IFS, GFS and ICON; ten days. No key. | `providers/open_meteo.py` |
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

**AI**

| Source | Used for | Where in the code |
|---|---|---|
| [Ollama](https://ollama.com), run locally (*optional*) | Runs the four small language models above on your own computer. | `slm/client.py` |
| Qwen3 4B, Llama 3.2 3B, Phi-4-mini, Gemma 3 4B | The second-opinion ensemble described above. Set in `OLLAMA_MODELS`. | `slm/ensemble.py`, `slm/pipeline.py` |
| Claude Opus 5.5 in Claude Code (Anthropic) | Wrote the code. Not used while the app runs. | see `CLAUDE.md` |
| Google Gemini, free version | Helped the team write prompts. Not used by the app. | |

**Software and fonts**

- Backend: Python 3.12, [FastAPI](https://fastapi.tiangolo.com), Uvicorn, HTTPX, Pydantic,
  python-dotenv, SQLite; tests with pytest, pytest-asyncio and respx; [uv](https://docs.astral.sh/uv/)
  and Ruff for tooling.
- Frontend: plain JavaScript modules and CSS, no framework; page tests with Node's built-in test runner.
- Fonts (SIL Open Font License, in `frontend/fonts/`): Doto, Google Sans Flex, JetBrains Mono.
- HTTPS for phones: a self-signed certificate made with OpenSSL.

---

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
`nowcast.before-upgrade.db`.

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
| Ten days, air quality | Open-Meteo | Open-Meteo |
| Rain imagery | none | around your places and along the route |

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

Engine thresholds live in `config/engine.toml`. Restart after changing either file.

## Local models

Install [Ollama](https://ollama.com), run `ollama pull <name>` for each model, and list them in
`OLLAMA_MODELS`. Any that take longer than `OLLAMA_TIMEOUT_SECONDS` are left out of that round.

## Code

In `frontend/js`, `views/` holds one file per panel, `map/` hides the two map engines behind one
interface, and only `api.js` talks to the server. To change the look, see `frontend/STYLING.md`.
The weather screen and the map are two modes of one page; `main.js` switches between them.
API docs are at `/docs` while the app runs; `/api/status` shows each source and model for
debugging (the page never does). Two people work on this repo: read `CLAUDE.md` first.

The small credit on the map is required by the map data licences. Please leave it in place.
