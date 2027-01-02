<p align="center"><img src="frontend/icons/icon-192.png" width="96" alt=""></p>

<h1 align="center">Nowcast</h1>

<p align="center">weather for the next few hours, checked along your route at the time you'll actually be there.<br>so you know if you're getting wet on the way, not just "rain at 5".</p>

<p align="center"><img src="docs/img/weather.jpg" width="300" alt="The weather for Amsterdam: 9° and partly cloudy, with a dot-matrix chart of rain chance by hour"> <img src="docs/img/route.jpg" width="300" alt="Directions from Haarlem to Amsterdam, with car, cycle and walk times and the weather on the way"></p>

Weather apps tell you it'll rain at 5 PM. Maps tell you the drive takes 40 minutes. Neither tells you whether you'll get wet on the way. Nowcast does: it chops your route into points, works out when you'll reach each one, and reads the forecast for that point at that time. The road gets coloured by the weather you'll meet, and you can leave later or switch between car, bike and walking to stay dry.

No accounts, no keys, no ads. Only coordinates and searches leave the server, to fetch forecasts, maps and routes.

## Get the app

| on | how |
|---|---|
| **Android** | download `nowcast-vX.apk` from [Releases](https://github.com/fa-wn/nowcast/releases/latest), open it, allow **Install unknown apps** for your browser once, then **Install**. Android 7 or newer. No browser needed |
| **iPhone** | open [nowcast-f4ho.onrender.com](https://nowcast-f4ho.onrender.com) in Safari, **Share → Add to Home Screen**. Apple doesn't allow installing apps from GitHub |
| **Windows, Mac, Linux** | the file marked for your system on [Releases](https://github.com/fa-wn/nowcast/releases/latest). The Mac one needs an Apple chip (M1 or newer) |

The Android app is an app of its own: its whole interface is inside the APK and opens at once, and only the weather comes from the server. When GitHub has a newer version, an **Update now** window downloads and installs it for you. Allow location and turn on alerts from the bell, and the app checks for alerts about every 15 minutes even when it's closed. The desktop app opens the hosted Nowcast.

## New in 0.1.4

| what | how it works |
|---|---|
| **Dotted icon** | the blue drop is made of dots again, 32 rows of them: finer than the chunky 0.1.2 one, and every dot fades out softly instead of ending in a hard edge |
| **Opening screen** | the same drop, drawn for the sharpest screens, stays up until the weather is there. On the website too, so a sleeping server no longer means a black page |

## New in 0.1.3

| what | how it works |
|---|---|
| **Its own app** | the Android app no longer opens Chrome. Updating from 0.1.2 keeps the app, but its saved places start fresh once, because they lived in Chrome |
| **Update now** | when a newer release is on GitHub, the app asks, downloads it and opens Android's installer. The first time, Android asks you to let Nowcast install updates |
| **Sharp icon and opening logo** | a smooth blue drop, drawn at every size |
| **Cleaner map** | the coloured rain radar is gone |
| **Tap your dot** | the map flies back to where you are |

## New in 0.1.2

| what | how it works |
|---|---|
| **Trips without signal** | press **Start** while you're online and the phone keeps the road, the map along it and the forecast. If the signal drops, your dot keeps moving along the saved road, and the app says how old the forecast is. A new route needs signal again |
| **Opens offline** | with no signal the app shows the last weather it saw, and when that was |
| **Update button** | the Android and desktop apps say when a newer version is on GitHub, with a button to get it. On 0.1.1 or older, install 0.1.2 by hand once |
| **New icon** | a blue pixel water drop, sharp at every size |
| **Clearer downloads** | the release page says which file is for which device |

## Run your own

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (`pip install uv` works).

```sh
uv run nowcast   # then open http://localhost:8000
```

It prints the address for your phone too. Don't double-click `index.html`, it needs the server. To put it online for everyone, `render.yaml` sets it up on Render's free plan (each phone gets its own places, no sign-up).

On Windows, if `uv` isn't recognised after `pip install uv`, use `python -m uv run nowcast` instead.

## Phone on your own server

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
| **Map Mode** | a clean map, search, saved places. tap your blue dot to jump back to you. drag one place onto another for the route between them |
| **Directions** | car, cycle, walk side by side. drag along the dots to try other leaving times, **Start** to follow it stop by stop |
| **Alerts** | saved trips warn you up to 4 hours before you leave. **Alert me** on a place watches it during hours you pick |

## How it decides

Every 10 minutes it pulls three separate weather models for each place and measures how fast pressure, rain, rain chance, gusts and storm energy are changing. A sudden change, like pressure falling 2 hPa in 2 hours on top of its usual daily dip, gets flagged as a shift coming. It also scores how much the models agree. An hour counts as rainy when at least half of them say so, or when any one says heavy rain. Every threshold lives in `config/engine.toml`.

Optionally, a small AI model running on your computer through Ollama gives a second opinion. It can only make Nowcast more careful, never less. Without it nothing is missing: the rules above decide every forecast and alert.

| source | used for |
|---|---|
| ECMWF, GFS, ICON (via Open-Meteo) | the forecast, three views to compare |
| MET Norway | backup forecast when Open-Meteo is over its daily limit |
| OSRM, Photon, OpenFreeMap, OpenStreetMap | routes, search and the map, no key |
| Open-Meteo place names, Nominatim | backup for search and place names when Photon says no |
| Google, WeatherAPI, OpenWeatherMap | optional, with a key in `.env` (see `.env.example`) |
| Ollama | optional local second opinion (`qwen3:1.7b`, fits a 4 GB GPU) |

| good at | not yet |
|---|---|
| the next few hours along a route | street-level detail (the models are 10–25 km squares) |
| catching sudden changes early | live traffic (only with a Google key) |

## How heavy it is

Measured on the current version, with three saved places.

| | phone app | server |
|---|---|---|
| download / install | 0.9 MB APK | about 130 MB with its Python packages |
| memory | about 5 MB of page memory, about 22 MB with the map open | about 100 MB |
| processor | next to nothing while the app is closed (see battery); a hidden app stops asking for updates | about 0.1% when idle, 0.07 s of work per refresh, every 10 minutes |
| storage | about 2 MB of cached app files, plus map tiles: roughly 5–10 MB for a 150 km trip, 2,500 tiles at most | about 1 MB of saved data |
| mobile data | about 550 KB the first time in a browser (the Android app already has those files inside), then about 2 KB a minute while it's open, plus map tiles as you move | Open-Meteo's free daily limit covers about 15 places at a 10-minute refresh; past that MET Norway keeps every place updated on its own |
| battery | with alerts on, the Android app wakes about every 15 minutes for one small check; with alerts off it does nothing in the background. Everywhere else alerts arrive by push | |

## Dev

```sh
uv run pytest                   # backend and page tests
cd frontend && npm test         # page logic only
```

`docs/CONTEXT.md` has how it's put together and why, `docs/PLAN.md` what's next.

Made by Prabhav Kuikel, Nirbhaya Shiwakoti, Sugyan Dhakal and Tanushree Oli.
