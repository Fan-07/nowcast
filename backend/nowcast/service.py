"""Ties it together: fetch -> analyse -> store -> rules now -> local models later -> alerts.

Weather is fetched for saved places (and the device's own position), and on demand for the
points along a road. Polling runs only while a page is open: alerts are shown there, and
lookups may cost money.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from .aggregator import Aggregator, build_providers
from .config import Settings
from .engine.analysis import analyse_spot
from .engine.events import reconcile
from .engine.headline import place_headline
from .engine.journey import (
    Departure,
    Forecaster,
    Path,
    Road,
    depart,
    departures,
    join,
    sample_indexes,
)  # fmt: skip
from .engine.outlook import day_condition, outlooks
from .engine.timeline import HOUR
from .errors import NoRoute, NotFound, PlaceLimit
from .geo import distance_km, timezone_at
from .live import LiveUpdates
from .providers import met_norway, radar
from .providers.base import TIMEOUT, SourceError
from .providers.google import GoogleMaps
from .providers.open_maps import OpenMaps
from .providers.open_meteo import fetch_air, fetch_days
from .push import Push
from .routing.plan import Plans
from .schema import FinalAssessment, Series, Spot
from .slm.facts import build_facts, chance_range
from .slm.pipeline import Job, ModelPipeline
from .store import Store
from .watcher import Watcher, next_window

log = logging.getLogger(__name__)
POLL_CHECK_SECONDS = 3
TIMELINE_HOURS = 24
MOVED_KM = 1  # smaller moves of the device do not change its weather
SAME_PLACE_KM = 0.03
DAYS_SECONDS = 3600  # the ten-day outlook changes slowly
RADAR_SECONDS = 300  # radar takes a new picture every 10 minutes
MODES = ("drive", "bicycle", "walk")
ROUTE_SECONDS = 900  # how long a computed road and its traffic stay good
AGENT = "Nowcast/0.1 (local weather app)"  # public map services refuse anonymous clients


class NowcastService:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        cfg: dict,
        aggregator: Aggregator | None = None,
        clock: Callable[[], float] = time.time,
        client: httpx.AsyncClient | None = None,
    ):
        self.settings, self.store, self.cfg, self.clock = settings, store, cfg, clock
        self.client = client or httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": AGENT})
        self._own_client = client is None
        self.aggregator = aggregator or Aggregator(
            build_providers(settings), cfg["window"]["max_age_hours"], self.client
        )
        self.maps = (
            GoogleMaps(settings.google_key, self.client)
            if settings.google_key
            else OpenMaps(
                settings.photon_url,
                settings.osrm_url,
                self.client,
                settings.osrm_bike_url,
                settings.osrm_foot_url,
            )
        )
        self.pipeline = ModelPipeline(settings, self._on_model_result, self._is_current)
        self.live = LiveUpdates()
        self._waiting: set[int] = set()  # places the local models are still judging
        self.watcher = Watcher(
            store, cfg, self.live, self.now, store.series, lambda pid: pid in self._waiting
        )
        self.push = Push(store, settings.db_path.parent, settings.contact, settings.vapid_key)
        self.watcher.on_raise = self._push_alert
        self._loop: asyncio.AbstractEventLoop | None = None
        self._sending: set[asyncio.Task] = set()
        self.last_refresh: int | None = None
        self.last_error: str | None = None
        self._lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []
        self._points: dict[tuple, tuple[int, list[Series]]] = {}  # unsaved points' weather
        self._roads: dict[tuple, tuple[int, tuple[Path, Road]]] = {}
        self._at_stops: dict[str, list[dict]] = {}  # weather at each stop, by trip or plan
        self.plans = Plans(store)
        self._days: dict[tuple, tuple[int, dict]] = {}
        self._radar: tuple[int, dict] = (0, {})
        self._zones: dict[tuple, str] = {}
        for p in store.places():
            self.aggregator.seed(store.series(p["id"]))

    def now(self) -> int:
        return int(self.clock())

    # --- lifecycle ---------------------------------------------------------------------------

    async def start(self, poll: bool = True) -> None:
        self._loop = asyncio.get_running_loop()
        self._tasks.append(asyncio.create_task(self.pipeline.run()))
        if poll:
            self._tasks.append(asyncio.create_task(self._poll()))

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks.clear()
        if self._own_client:
            await self.client.aclose()

    async def _poll(self) -> None:
        while True:
            if self.live.watched or self.push.wanted:  # a phone with push needs no open page
                try:
                    await self.poll_once()
                except Exception as e:
                    self.last_error = str(e)[:200]
                    log.exception("refresh failed; trying again later")
            await asyncio.sleep(POLL_CHECK_SECONDS)

    def _push_alert(self, alert: dict) -> None:
        """Sends in the background; alerts can be raised from request threads too."""
        if not self._loop or not self.push.wanted:
            return

        def go() -> None:
            task = self._loop.create_task(self.push.send(alert, self.now()))
            self._sending.add(task)
            task.add_done_callback(self._sending.discard)

        self._loop.call_soon_threadsafe(go)

    async def poll_once(self) -> bool:
        """Refresh everything if it is due. True when a refresh was made."""
        if self.last_refresh and self.now() - self.last_refresh < self.settings.poll_minutes * 60:
            return False
        await self.refresh()
        await self.check_trips()
        return True

    # --- places ------------------------------------------------------------------------------

    async def _timezone(self, lat: float, lon: float) -> str:
        key = (round(lat, 1), round(lon, 1))
        if key not in self._zones:
            self._zones[key] = timezone_at(lat, lon)
        return self._zones[key]

    async def add_place(self, name: str, role: str, lat: float, lon: float) -> dict:
        saved = [p for p in self.store.places() if p["role"] != "here"]
        same = next(
            (p for p in saved if distance_km(p["lat"], p["lon"], lat, lon) < SAME_PLACE_KM), None
        )
        if same:
            return self.update_place(same["id"], name, role or same["role"])
        if len(saved) >= self.settings.max_places:
            raise PlaceLimit(self.settings.max_places)
        place = self.store.insert_place(name, role, lat, lon, await self._timezone(lat, lon))
        await self.refresh([place["id"]])
        return place

    def update_place(self, place_id: int, name: str, role: str) -> dict:
        if not self.store.place(place_id):
            raise NotFound("place")
        self.store.update_place(place_id, name, role)
        self.watcher.check_places()
        return self.store.place(place_id)

    def remove_place(self, place_id: int) -> None:
        if not self.store.place(place_id):
            raise NotFound("place")
        for w in self.store.watches():
            if w["place_id"] == place_id:
                self.store.delete_alert(f"watch:{w['id']}")
        self.store.delete_place(place_id)
        self.aggregator.forget(place_id)
        self.watcher.forget(f"place:{place_id}")

    async def locate(self, lat: float, lon: float) -> dict:
        """Where the device is now. Keeps one 'here' place, refreshed when it has really moved."""
        here = self.store.place_with_role("here")
        if here and distance_km(here["lat"], here["lon"], lat, lon) < MOVED_KM:
            return here
        timezone = await self._timezone(lat, lon)
        here = self.store.place_with_role("here")  # another page may have got here first
        if here:
            self.store.move_place(here["id"], "Your location", lat, lon, timezone)
            self.aggregator.forget(here["id"])
            self.store.delete_alert(f"place:{here['id']}")
        else:
            here = self.store.insert_place("Your location", "here", lat, lon, timezone)
        await self.refresh([here["id"]])
        return self.store.place(here["id"])

    # --- the refresh cycle -------------------------------------------------------------------

    async def refresh(self, only: list[int] | None = None) -> None:
        await self.pipeline.probe()  # before the analysis, which hands the models their jobs
        async with self._lock:
            now = self.now()
            places = [p for p in self.store.places() if only is None or p["id"] in only]
            if places:
                spots = [Spot(id=p["id"], latitude=p["lat"], longitude=p["lon"]) for p in places]
                data = await self.aggregator.refresh(spots, now)
                for p in places:
                    if self.store.place(p["id"]):  # it may have been removed meanwhile
                        self.store.save_series(data.get(p["id"], []))
                        self._analyse(p, data.get(p["id"], []), now)
            self.store.prune(now)
            if only is None:
                self.last_refresh, self.last_error = now, None
        self.watcher.check_places()

    def _analyse(self, place: dict, series: list[Series], now: int) -> None:
        analysis = analyse_spot(place["id"], series, now, self.cfg)
        self.store.save_analysis(analysis)
        changes = reconcile(self.store.active_events(place["id"]), analysis.shifts, now)
        for event in changes.created + changes.updated + changes.expired:
            self.store.save_event(event)
        if not analysis.has_data:
            return
        self.store.save_assessment(
            place["id"],
            FinalAssessment(**analysis.rules.model_dump(), method="rules", computed_at=now),
        )
        if self.pipeline.ready:
            self._waiting.add(place["id"])
            self.pipeline.submit(
                Job(
                    spot_id=place["id"],
                    computed_at=now,
                    facts=build_facts(place["name"], series, analysis, now, self.cfg),
                    rules=analysis.rules,
                    chance_range=chance_range(series, now, self.cfg),
                    urgent=changes.fired,
                )
            )

    def _is_current(self, job: Job) -> bool:
        analysis = self.store.analysis(job.spot_id)
        current = analysis is not None and analysis.computed_at == job.computed_at
        if not current:
            self._waiting.discard(job.spot_id)
        return current

    async def _on_model_result(self, job: Job, final: FinalAssessment) -> None:
        self.store.save_assessment(job.spot_id, final)
        self._waiting.discard(job.spot_id)
        self.watcher.check_places()

    # --- roads, and weather at points nobody saved -------------------------------------------

    async def _weather_at(self, points: list[tuple[float, float]]) -> list[list[Series]]:
        """About 1 km precision, shared between routes and kept for one polling interval."""
        now, keys = self.now(), [(round(lat, 2), round(lon, 2)) for lat, lon in points]
        oldest = now - self.settings.poll_minutes * 60
        self._points = {k: v for k, v in self._points.items() if v[0] > oldest}
        due = list(dict.fromkeys(k for k in keys if k not in self._points))
        if due:
            spots = [Spot(id=i, latitude=lat, longitude=lon) for i, (lat, lon) in enumerate(due)]
            found = await self.aggregator.fetch(spots, now)
            for i, k in enumerate(due):
                if found.get(i):
                    self._points[k] = (now, found[i])
        if any(k not in self._points for k in keys):
            raise SourceError("has no answer right now")
        return [self._points[k][1] for k in keys]

    async def forecast(self, lat: float, lon: float) -> dict:
        """A point the user is looking at but has not saved."""
        series = (await self._weather_at([(lat, lon)]))[0]
        now = self.now()
        hours = outlooks(series, now, TIMELINE_HOURS, self.cfg)
        lead = self.cfg["window"]["lead_hours"] + 1
        return {
            "timezone": await self._timezone(lat, lon),
            **_forecast(hours, place_headline(hours[:lead], series, now)),
            "updated_at": max((s.fetched_at for s in series), default=now),
        }

    async def days(self, lat: float, lon: float) -> dict:
        """The next ten days and the air right now, for any point."""
        now, key = self.now(), (round(lat, 2), round(lon, 2))
        self._days = {k: v for k, v in self._days.items() if now - v[0] < DAYS_SECONDS}
        if key not in self._days:
            (timezone, rows), air = await asyncio.gather(self._ten_days(*key, now), self._air(*key))
            for r in rows:
                r["condition"] = day_condition(
                    r.pop("code"), r["chance"], r["rain"], r.pop("cloud")
                )
            self._days[key] = (now, {"timezone": timezone, "days": rows, "air": air})
        return self._days[key][1]

    async def _ten_days(self, lat: float, lon: float, now: int) -> tuple[str, list[dict]]:
        """Open-Meteo, or MET Norway when Open-Meteo has no answer (it has a daily limit)."""
        try:
            return await fetch_days(self.client, lat, lon)
        except SourceError as e:
            log.warning("ten days from MET Norway instead (Open-Meteo: %s)", e)
            timezone = await self._timezone(lat, lon)
            return timezone, await met_norway.fetch_days(self.client, lat, lon, timezone, now)

    async def radar(self) -> dict:
        """The newest radar picture, or no tiles when radar is off or out of reach."""
        if not self.settings.radar:
            return {"tiles": ""}
        now = self.now()
        if now - self._radar[0] >= RADAR_SECONDS:
            try:
                self._radar = (now, await radar.latest(self.client))
            except SourceError as e:
                log.warning("no radar (%s)", e)
                return self._radar[1] or {"tiles": ""}
        return self._radar[1]

    async def _air(self, lat: float, lon: float) -> int | None:
        try:
            return await fetch_air(self.client, lat, lon)
        except SourceError as e:
            log.warning("no air quality (%s)", e)
            return None

    async def _road(self, stops: list[dict], mode: str = "drive") -> tuple[Path, Road]:
        key = (mode, *((round(s["lat"], 5), round(s["lon"], 5)) for s in stops))
        now = self.now()
        self._roads = {k: v for k, v in self._roads.items() if now - v[0] < ROUTE_SECONDS}
        if key not in self._roads:
            road = await self.maps.route(stops, mode)
            if not road.legs or not all(road.legs):
                raise NoRoute
            self._roads[key] = (now, (join(road.legs), road))
        return self._roads[key][1]

    async def _journey(
        self, stops: list[dict], mode: str = "drive"
    ) -> tuple[Path, list[int], Forecaster]:
        path, _ = await self._road(stops, mode)
        samples = sample_indexes(path)
        series = await self._weather_at([path.points[i] for i in samples])
        return path, samples, Forecaster(series, self.cfg)

    async def route(
        self, stops: list[dict], around: int | None = None, mode: str = "drive"
    ) -> dict:
        """around: show departures near this time instead of from now on."""
        path, samples, forecast = await self._journey(stops, mode)
        _, road = await self._road(stops, mode)
        offsets, named = _timing(path, samples)
        timezone = await self._timezone(stops[0]["lat"], stops[0]["lon"])
        start = max(self.now(), (around or 0) - 2 * HOUR)
        offset = int(datetime.fromtimestamp(start, ZoneInfo(timezone)).utcoffset().total_seconds())
        return {
            "mode": mode,
            "timezone": timezone,
            "traffic": [
                {"speed": t.speed, "points": [[round(a, 5), round(b, 5)] for a, b in t.points]}
                for t in road.traffic
            ],
            "warnings": road.warnings,
            "delay": round(road.delay),
            "points": [[round(lat, 5), round(lon, 5)] for lat, lon in path.points],
            "seconds": [round(t) for t in path.seconds],
            "metres": [round(m) for m in path.metres],
            "stops": path.stops,
            "steps": path.steps,
            "samples": samples,
            "departures": [
                d.model_dump() for d in departures(forecast, offsets, named, start, offset)
            ],
        }

    async def modes(self, stops: list[dict]) -> list[dict]:
        """Car, bike and on foot side by side: how long, how far, and the worst weather met
        leaving now. A way that can't be found here says so instead."""

        async def one(mode: str) -> dict:
            try:
                path, road = await self._road(stops, mode)
            except NoRoute:
                return {"mode": mode, "error": "No way found"}
            except SourceError as e:
                return {"mode": mode, "error": f"Directions {e}"}
            out = {
                "mode": mode, "seconds": round(path.seconds[-1]), "metres": round(path.metres[-1]),
                "delay": round(road.delay),
                "points": [[round(a, 5), round(b, 5)] for a, b in path.points[:: max(1, len(path.points) // 200)]],
            }  # fmt: skip
            if found := await self._along(stops, mode, self.now()):
                departure, _ = found
                out |= {"condition": departure.condition, "chance": departure.chance}
            return out

        return list(await asyncio.gather(*(one(m) for m in MODES)))

    async def _along(
        self, stops: list[dict], mode: str, leaves: int
    ) -> tuple[Departure, list[dict]] | None:
        """The weather met leaving at `leaves`, and at each stop on arrival."""
        try:
            path, samples, forecast = await self._journey(stops, mode)
        except (SourceError, NoRoute) as e:
            log.warning("could not look along a road (%s)", e or type(e).__name__)
            return None
        offsets, named = _timing(path, samples)
        if not (found := depart(forecast, offsets, named, leaves)):
            return None
        at_stops = [
            {"at": int(leaves + offsets[k])}
            | found.samples[k].model_dump(include={"condition", "temperature", "is_day"})
            for k in sorted(named)
        ]
        return found, at_stops

    # --- the movement plan being followed now -----------------------------------------------

    async def start_plan(self, name: str, stops: list[dict], mode: str) -> dict:
        self.watcher.forget("plan")
        self.plans.start(name, stops, mode, self.now())
        await self.check_plan()
        return self.plan()

    async def change_plan(self, stops: list[dict]) -> dict | None:
        """With fewer than two stops left there is nowhere to go, so the plan ends."""
        if not self.plans.get():
            raise NotFound("movement plan")
        if len(stops) < 2:
            self.end_plan()
            return None
        self.plans.change(stops)
        await self.check_plan()
        return self.plan()

    def end_plan(self) -> None:
        self.plans.end()
        self._at_stops.pop("plan", None)
        self.watcher.forget("plan")

    def plan(self) -> dict | None:
        plan = self.plans.get()
        return plan and plan | {"at_stops": self._at_stops.get("plan")}

    async def check_plan(self) -> None:
        """A plan leaves now, every time it is checked."""
        if not (plan := self.plans.get()):
            return
        found = await self._along(plan["stops"], plan["mode"], self.now())
        if not found or not self.plans.get():
            return
        departure, self._at_stops["plan"] = found
        self.watcher.settle(
            "plan", plan["started_at"], plan["name"], departure.headline, departure.arrive
        )
        self.live.publish()

    # --- recurring trips ---------------------------------------------------------------------

    async def save_trip(self, trip_id: int | None, body: dict) -> dict:
        if trip_id and not self.store.trip(trip_id):
            raise NotFound("trip")
        first = body["stops"][0]
        body["timezone"] = await self._timezone(first["lat"], first["lon"])
        if trip_id:
            self._at_stops.pop(f"trip:{trip_id}", None)
            self.store.update_trip(trip_id, **body)
            self.store.delete_alert(f"trip:{trip_id}")
        else:
            trip_id = self.store.insert_trip(**body)["id"]
        await self.check_trips()
        return self.store.trip(trip_id)

    def remove_trip(self, trip_id: int) -> None:
        if not self.store.trip(trip_id):
            raise NotFound("trip")
        self.store.delete_trip(trip_id)
        self._at_stops.pop(f"trip:{trip_id}", None)
        self.watcher.forget(f"trip:{trip_id}")

    async def check_trips(self) -> None:
        """Look along the road of every trip leaving within a day, for the weather at its stops.
        Only one leaving within the nowcast window can raise an alert. Later trips cost nothing."""
        now, lead = self.now(), self.cfg["window"]["lead_hours"] * HOUR
        for trip in self.store.trips():
            leaves = self._next_departure(trip)
            if leaves > now + TIMELINE_HOURS * HOUR:
                self._at_stops.pop(f"trip:{trip['id']}", None)
                continue
            found = await self._along(trip["stops"], trip["mode"], leaves)
            if not found or not self.store.trip(trip["id"]):
                continue
            departure, self._at_stops[f"trip:{trip['id']}"] = found
            if leaves <= now + lead:
                self.watcher.settle(
                    f"trip:{trip['id']}", leaves, trip["name"], departure.headline, departure.arrive
                )
        await self.check_plan()
        self.live.publish()

    def _next_departure(self, trip: dict) -> int:
        hour, minute = map(int, trip["depart"].split(":"))
        later = (hour * 60 + minute + 1) % 1440
        finish = f"{later // 60:02}:{later % 60:02}"
        return next_window(trip["depart"], finish, trip["days"], trip["timezone"], self.now())[0]

    # --- windows the user asked about --------------------------------------------------------

    def add_watch(self, place_id: int, kind: str, start: str, finish: str, days: str) -> dict:
        if not self.store.place(place_id):
            raise NotFound("place")
        watch = self.store.insert_watch(place_id, kind, start, finish, days)
        self.watcher.check_places()
        return watch

    def remove_watch(self, watch_id: int) -> None:
        if not self.store.watch(watch_id):
            raise NotFound("alert")
        self.store.delete_watch(watch_id)
        self.watcher.forget(f"watch:{watch_id}")

    # --- what the page reads -----------------------------------------------------------------

    def state(self) -> dict:
        places = []
        for p in self.store.places():
            hours = self.watcher.hours(p["id"], TIMELINE_HOURS)
            fetched = max((s.fetched_at for s in self.store.series(p["id"])), default=None)
            places.append(
                p
                | _forecast(hours, self.watcher.headline(p["id"], hours))
                | {"updated_at": fetched}
            )
        trips = [
            t
            | {
                "next_departure": self._next_departure(t),
                "at_stops": self._at_stops.get(f"trip:{t['id']}"),
            }
            for t in self.store.trips()
        ]
        return {
            "now": self.now(),
            "places": places,
            "trips": trips,
            "plan": self.plan(),
            "watches": self.store.watches(),
            "alerts": [
                {k: a[k] for k in ("id", "subject", "label", "created_at")}
                | {"headline": a["headline"].model_dump()}
                for a in self.store.open_alerts(self.now())
            ],
        }


def _forecast(hours, headline) -> dict:
    return {
        "hours": [h.model_dump() for h in hours],
        "headline": headline.model_dump() if headline else None,
    }


def _timing(path: Path, samples: list[int]) -> tuple[list[float], set[int]]:
    stops = set(path.stops)
    return [path.seconds[i] for i in samples], {k for k, i in enumerate(samples) if i in stops}
