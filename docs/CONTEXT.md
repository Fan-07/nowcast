# Where Nowcast is at

Everything we decided and built, in one place, so nobody has to dig through old chats.
Last updated 2026-12-18.

## What it is

A 0–4 hour weather app that checks your route at the time you'll actually be on each bit of it.
Built by Team 17 for the pre-hackathon. Runs on one laptop; phones open it over the local network.

## How it's put together

| Part | Where | Notes |
|---|---|---|
| Server | `backend/nowcast/main.py`, `service.py` | FastAPI, one process, SQLite in `data/` |
| Weather sources | `backend/nowcast/providers/` | Open-Meteo (ECMWF, GFS, ICON, 15-min), MET Norway when Open-Meteo is over its limit, optional WeatherAPI / OpenWeatherMap / Google keys |
| Engine | `backend/nowcast/engine/` | 1 h and 2 h changes, shift events, agreement score, risk rules, outlook, headline |
| Routes | `backend/nowcast/routing/`, `providers/open_maps.py` | OSRM + Photon without keys, Google with one |
| Local AI | `backend/nowcast/slm/` | Ollama models vote; can only raise caution. Optional |
| Alerts | `watcher.py`, `live.py`, `frontend/js/notifications.js` | Stored alerts, pushed to open pages over SSE, browser notifications and a chime |
| Frontend | `frontend/` | Plain ES modules, no build. Styling only through `styles/tokens.css` (tests enforce it) |
| Thresholds | `config/engine.toml` | Every number the engine uses |

## Decisions we made

- The rules engine does all the maths. AI models only give a second opinion and can't lower a warning.
- No keys needed. Every Google feature has a free fallback.
- Weather is fetched only while a page is open, to stay under Open-Meteo's free limit.
- HTTPS with a self-signed certificate on port 8443, because phones only share location over HTTPS.
- No accounts. Whoever can reach the laptop can use it.

## What's never been tested for real

- The app on an actual phone, end to end.
- Ollama (it wasn't installed on the demo laptop).
- Google mode (we never had a key).
- Notifications and the chime on a phone.

## Known problems

See [PLAN.md](PLAN.md) for the full list and what we're doing about each one.

## Old docs

`docs/superpowers/` has the first design and build plan from 2026-12-13. Some of it is out of date
(it says no phones and no hosting, which is exactly what we now want), so trust this file first.
