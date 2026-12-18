# Plan: from laptop demo to a phone nowcast that actually works

Honest version first: the app works well as a demo on one laptop, but it isn't yet a phone app
and it isn't really a nowcast. Here's what's wrong and the order we fix it in.

## What's wrong

| # | Problem | Why it matters |
|---|---|---|
| 1 | "Rapid pressure drop" fires every afternoon in warm places | Pressure dips 2–3 hPa every day on its own (the daily pressure tide), which crosses our 2 hPa/2 h line. False alarms teach people to ignore alerts |
| 2 | It's hourly models on a 10–25 km grid, no radar | A nowcast should know where it's raining *right now*. Ours only knows what the models guessed |
| 3 | The phone only works next to the laptop | Same Wi-Fi, an IP that changes, a scary certificate warning. Leave the house and it's gone |
| 4 | No install, no background alerts | Not a home-screen app, and alerts only arrive while the page is open. A phone closes it fast |
| 5 | Weather only refreshes while a page is open | Saved trips can't warn you 4 hours ahead if nobody's looking |
| 6 | No login on the network | Anyone on the same Wi-Fi can see and change your places and trips |
| 7 | Never tested on a phone, with Ollama, or with a Google key | We don't know what breaks |

## Order

| Step | What | Needs a decision? |
|---|---|---|
| 1 | Fix the pressure false alarm: compare each change with the same hours on the other forecast days, so the daily tide cancels out | No |
| 2 | Make it installable: web app manifest, icons, a service worker that caches the app shell | No |
| 3 | Radar layer: show where it's raining now on the map (RainViewer's free tiles: past 2 h, zoom ≤ 7, credit required, no forecast frames since Jan 2026) | No |
| 4 | Host it somewhere with a real HTTPS address, so the phone works anywhere | **Yes: where** |
| 5 | Background refresh for saved places and trips, plus Web Push so alerts reach a locked phone | After step 4 |
| 6 | A simple passcode once it's on the internet | After step 4 |
| 7 | Test on real phones (Android Chrome, iPhone Safari as an installed app), write down what breaks, fix it | After step 4 |
| 8 | Try Ollama for real on the laptop; drop it if it's too slow to matter | No |

Steps 1–3 don't depend on anything and come first. Steps 4–7 need a host, because push alerts
and "works away from home" are impossible while the server lives on a laptop on Wi-Fi.
