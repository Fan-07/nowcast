Nowcast
"Yesterday, maybe I was wet, But today, we're sworn enemies with moisture." 

An Advanced Rain Avoidance System (ARAS).Hyper-local weather for the next few hours, checked
along your route at the time you'll actually be there.

Our Team

Team 17, built for a pre-hackathon.

| Member | Role | Work |
|---|---|---|
| Nirbhaya Shiwakoti | Leader | user impact and lead tester |
| Sugyan Dhakal | Researcher | prompting assistance and UI/UX pioneer  | 
| Tanushree Oli | Pitcher and presenter | study, background and pitching research |
| Prabhav Kuikel | Coder | coded, debugged, and pushed the main project through |

but everybody did have fun tho

What it does

Weather apps tell you it will rain at 5 PM. Maps tell you the drive takes 40 minutes. Neither tells
you whether you'll get wet on the way. Nowcast does: it splits your route into points, works out when
you'll reach each one, and reads the forecast for that point at that time. The road is coloured by
the weather you'll meet. You can then leave later, or switch between car, bike and walking, to stay
dry. It doesn't reroute around rain on its own; it shows you the options and you choose.

How to use it

- **Your weather:** open the app and allow location. You get now, the next 24 hours and ten days.
- **Movement plan:** tap **Map Mode**, search a place, tap **Directions**, then pick **Car**, **Cycle**
  or **Walk**. Drag along the dots to try other leaving times, then tap **Start**. Each stop shows
  when you'll get there and the weather then. **X** removes a stop, and **End Movement Plan** ends it.
- **Drag to route:** on the map, drag from one saved place onto another to get the route between them.
- **Saved trips and alerts:** save a route you take often and you're warned up to 4 hours before you
  leave if the weather turns. **Alert me** on a place watches it during hours you pick.

How it works

Every 10 minutes while the app is open, Nowcast pulls three independent weather models for each place.
For each source it measures how fast pressure, rain, rain chance, gusts and storm energy (CAPE) are
changing. Sudden changes, such as pressure falling 2 hPa in 2 hours, are flagged as a coming shift.
It also scores how much the sources agree. An hour counts as rainy when at least half the sources say
so, or when any one says heavy rain. All thresholds are in `config/engine.toml`.

Optionally, four small AI models run locally through Ollama and give a second opinion on each saved
place. They can only raise caution, never lower it below the rule-based result. Ollama wasn't
installed on our demo machine, so the demo ran on the rules and weather models alone.

Everything runs on your own computer: the server, the database, the engine and the AI. Only
coordinates and searches go out, to fetch forecasts, maps and routes.

Sources

| Source | Type | Used for |
|---|---|---|
| ECMWF IFS 0.25° (via Open-Meteo) | Weather model | Forecast, about 25 km grid |
| NOAA GFS (via Open-Meteo) | Weather model | Forecast, independent second view |
| DWD ICON (via Open-Meteo) | Weather model | Forecast, third view to break ties |
| Open-Meteo Air Quality API | API | US AQI |
| Qwen3 4B, Llama 3.2 3B, Phi-4-mini, Gemma 3 4B (via Ollama) | Local AI, optional | Second opinion on risk |
| Google Weather, Maps, Places, Geocoding, Routes | API, optional (key) | Extra forecast, rain imagery, map, search, traffic |
| WeatherAPI.com, OpenWeatherMap | API, optional (key) | Extra forecasts |
| MET Norway Locationforecast (api.met.no) | API | Forecast without a key; takes over when Open-Meteo is over its daily limit |
| timezonefinder | Library | Each place's timezone, looked up offline |
| ipwho.is, ipapi.co | API | Rough location from your internet connection when the browser can't find you |
| OSRM demo server, FOSSGIS OSRM | API | Car, bike and walking routes without a key |
| Photon (Komoot) | API | Search and place names without a key |
| MapLibre GL, OpenFreeMap, OpenStreetMap | Library and map data | The map without a key |
| Claude Opus 5.5 in Claude Code | AI, development only | Wrote the code and tests |
| Google Gemini (free) | AI, development only | Turned our ideas into clear prompts for Claude |

Limits

- The forecast grid is roughly 10 to 25 km, so it isn't street-level.
- Alerts need the app open (a background tab is fine).
- Traffic and rain imagery need a Google key, which we didn't use.
- Phones need the https address to share location.

Run

NOTE: don't just double-click `index.html`. Run the commands below.

You need Python 3.12 or newer. Install uv:
```sh
pip install uv
```

Then run the app:
```sh
uv run nowcast   # then open http://localhost:8000
uv run pytest    # tests
```

**Windows: `'uv' is not recognized as an internal or external command`**

`pip install uv` worked, but pip put `uv.exe` in a folder Windows doesn't search
(for example `C:\Users\<you>\AppData\Roaming\Python\Python3xx\Scripts`). Run it through
Python instead, which always works:
```sh
python -m uv run nowcast    # then open http://localhost:8000
python -m uv run pytest     # tests
```

To make plain `uv` work from then on, do one of these, then open a new terminal:
- Install uv with its own installer, which adds itself to PATH (in PowerShell):
  `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- Or add the Scripts folder above to PATH: Start → "Edit environment variables for your
  account" → **Path** → **New** → paste the folder → OK.

Note that `pip uv` is not a command; it's `pip install uv`, then `python -m uv ...`.

No `.env` file or keys are needed. Optional keys and settings are in `.env.example`.

Troubleshooting

**"Can't get that right now. Try again in a minute."**
The app couldn't get weather. Open-Meteo, the main free source, allows a limited number of
requests per day *per internet connection*, not per person. Many internet providers share one
address between many customers, so the limit can run out even on your first try. The app then
uses MET Norway on its own (see below). If that fails too:
- wait until the next day, when Open-Meteo's limit resets, or
- use another network, such as a phone hotspot, or
- add a free key from weatherapi.com or openweathermap.org: copy `.env.example` to `.env`
  and fill in `WEATHERAPI_KEY` or `OPENWEATHERMAP_KEY`.

**"Finding you took too long."**
The browser couldn't find your location. Windows PCs find their position mainly from nearby
Wi-Fi networks, so a desktop on a cable often can't. The app then falls back to a rough
location from your internet connection. For a precise one:
- Windows **Settings → Privacy & security → Location**: turn it on, including desktop apps.
- Turn Wi-Fi on, even if you're on a cable.
- In the browser, click the icon left of the address and set **Location → Allow**.
- Or search for your city in the app instead.
- Phones only share location over HTTPS. Open `https://<computer-ip>:8443` and accept the
  certificate warning the first time.

When a free service is unavailable

The app keeps working without keys:
- **Weather:** Open-Meteo and MET Norway are both asked. If Open-Meteo hits its daily limit,
  the app stops asking it for an hour and uses MET Norway alone, for the forecast and the
  10-day view. Gusts, visibility and air quality are blank until Open-Meteo is back.
  Outside the Nordic countries MET Norway gives no chance of rain, so 0% shows even when a
  little rain is forecast.
- **Location:** the page first asks for a precise position, then for a rough one, and as a
  last resort estimates your town from your internet connection (ipwho.is, then ipapi.co).
  Those services see your public IP address, as any website does; nothing else is sent.
  It switches to a precise position if one arrives later.
- **Timezones** are looked up offline, so they never depend on a web service. On Windows,
  Python has no timezone data of its own, so the project installs `tzdata` there.
