# Nowcast

Team 17: Nirbhaya Shiwakoti (leader), Sugyan Dhakal (research), Tanushree Oli (pitch), Prabhav Kuikel (code).

Nowcast is basically an ARAS, an Advanced Rain Avoidance System. Normal weather apps tell you it'll
rain at 5. Maps tell you the drive is 40 minutes. Neither tells you if you'll get wet on the way.
Nowcast checks the weather along your route for the exact time you'll be at each part of it, so you
can leave later or switch between car, bike and walking to stay dry. It doesn't reroute around rain
for you though, you pick.

How to use it: open it and allow location, and you get your weather. Hit **Map Mode**, search a
place, tap **Directions**, pick Car/Cycle/Walk, drag the dots to try other leaving times, then
**Start**. That's your movement plan: every stop shows when you'll get there and the weather then,
X removes a stop, **End Movement Plan** ends it. You can also just drag from one saved place to
another on the map to get a route. Save trips you do often and it warns you up to 4 hours before.

How it works: every 10 minutes it pulls three weather models (ECMWF, GFS and ICON, through
Open-Meteo). These are physics simulations, not AI. It checks how fast stuff like pressure and rain
is changing and whether the models agree, and alerts you if things turn bad. There's also optional
local AI (Qwen3 4B, Llama 3.2 3B, Phi-4-mini, Gemma 3 4B on Ollama). They only give a second
opinion and can only make it more cautious, never less. Ollama wasn't installed on our demo laptop,
so the demo ran without them. Everything runs on your own computer. Only coordinates and searches
go out, to get forecasts, maps and roads.

Downsides: the forecast grid is roughly 10 to 25 km, so it's not street-level. Alerts need the app
open. Traffic and rain radar need a Google key, which we didn't have. Phones need the https address
for location. As for how it was made, the free version of Google Gemini helped us turn our messy
ideas into proper prompts, and Claude Opus 5.5 (in Claude Code) wrote the code and tests. We
decided what to build and tested it.

Run it with `uv run nowcast` and open http://localhost:8000. Settings are in `.env.example`.
