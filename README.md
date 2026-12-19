<p align="center"><img src="frontend/icons/icon-192.png" width="96" alt=""></p>

<h1 align="center">Nowcast</h1>

<p align="center">weather for the next few hours, checked along your route at the time you'll actually be there.<br>so you know if you're getting wet on the way, not just "rain at 5".</p>

<p align="center"><img src="docs/img/weather.jpg" width="300" alt="The weather for Amsterdam: 9° and partly cloudy, with a dot-matrix chart of rain chance by hour"> <img src="docs/img/route.jpg" width="300" alt="Directions from Haarlem to Amsterdam, with car, cycle and walk times and the weather on the way"></p>

Weather apps tell you it'll rain at 5 PM. Maps tell you the drive takes 40 minutes. Neither tells you whether you'll get wet on the way. Nowcast does: it chops your route into points, works out when you'll reach each one, and reads the forecast for that point at that time. The road gets coloured by the weather you'll meet, and you can leave later or switch between car, bike and walking to stay dry.

It runs on your own computer and your phone opens it like an app. No accounts, no keys, no ads. Only coordinates and searches leave the machine, to fetch forecasts, maps and routes.

## Run it

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (`pip install uv` works).

```sh
uv run nowcast   # then open http://localhost:8000
```

It prints the address for your phone too. Don't double-click `index.html`, it needs the server.

On Windows, if `uv` isn't recognised after `pip install uv`, use `python -m uv run nowcast` instead.

## On your phone

| step | what to do |
|---|---|
| 1 | phone on the same Wi-Fi as the computer, open the `https://…:8443` address Nowcast printed |
| 2 | the first time, the browser warns about the certificate: **Advanced → Proceed** |
| 3 | allow location, and turn on notifications from **Alerts** |
| 4 | add it to the home screen: Chrome **⋮ → Add to Home screen**, Safari **Share → Add to Home Screen** |

Away from home: set `NOWCAST_TUNNEL=on` in `.env` (needs `cloudflared`). It prints a link with a passcode in it. Open that once on the phone and you're in. The link changes every time Nowcast starts.

## What's in it

| screen | what happens there |
|---|---|
| **Weather** | now, the next 24 hours as dots, and ten days. tap a place to switch |
| **Map Mode** | live rain radar, search, saved places. drag one place onto another for the route between them |
| **Directions** | car, cycle, walk side by side. drag along the dots to try other leaving times, **Start** to follow it stop by stop |
| **Alerts** | saved trips warn you up to 4 hours before you leave. **Alert me** on a place watches it during hours you pick |

## How it decides

Every 10 minutes it pulls three separate weather models for each place and measures how fast pressure, rain, rain chance, gusts and storm energy are changing. A sudden change, like pressure falling 2 hPa in 2 hours on top of its usual daily dip, gets flagged as a shift coming. It also scores how much the models agree. An hour counts as rainy when at least half of them say so, or when any one says heavy rain. Every threshold lives in `config/engine.toml`.

Optionally, a few small AI models run locally through Ollama and give a second opinion. They can only make it more careful, never less.

| source | used for |
|---|---|
| ECMWF, GFS, ICON (via Open-Meteo) | the forecast, three views to compare |
| MET Norway | backup forecast when Open-Meteo is over its daily limit |
| RainViewer | live radar on the map |
| OSRM, Photon, OpenFreeMap, OpenStreetMap | routes, search and the map, no key |
| Google, WeatherAPI, OpenWeatherMap | optional, with a key in `.env` (see `.env.example`) |
| Ollama | optional local second opinion |

| good at | not yet |
|---|---|
| the next few hours along a route | street-level detail (the models are 10–25 km squares) |
| catching sudden changes early | alerts with the app closed (it has to be open, a background tab is fine) |
| working with no keys at all | working when the computer is off |

## Dev

```sh
uv run pytest                   # backend and page tests
cd frontend && npm test         # page logic only
```

`docs/CONTEXT.md` has how it's put together and why, `docs/PLAN.md` what's next.

Made by Prabhav Kuikel, Nirbhaya Shiwakoti, Sugyan Dhakal and Tanushree Oli.
