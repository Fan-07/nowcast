"""Cross-checks the Movement Plan against the nowcast and raises alerts when a window turns wet."""

import logging
from collections.abc import Callable
from datetime import datetime, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..schema import City
from ..store import Store
from .check import SpotForecast, at, build_windows, judge, next_window, today
from .hub import Hub
from .models import PlanAlert, PlanView, PlanWindow, StopInput
from .store import PlanStore

log = logging.getLogger(__name__)
SIMULATION_SECONDS = 15 * 60
LEVEL_WORDS = {
    "watch": "rain or strong gusts",
    "warning": "heavy rain or a storm",
    "severe": "a severe storm",
}
SOURCE_WORDS = {
    "rules": "forecast sources",
    "ensemble": "local models",
    "simulated": "simulation",
}


class PlanError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class PlanService:
    def __init__(self, store: Store, hub: Hub, cfg: dict, clock: Callable[[], float]):
        self.store = store
        self.plans = PlanStore(store)
        self.hub = hub
        self.cfg = cfg
        self.clock = clock
        self.simulations: dict[str, int] = {}  # window key -> simulated until

    @property
    def horizon(self) -> int:
        return self.cfg["window"]["lead_hours"] * 3600

    def _city(self) -> City:
        city = self.store.current_city()
        if not city:
            raise PlanError(409, "Choose a city first")
        return city

    @staticmethod
    def zone(city: City) -> tzinfo:
        try:
            return ZoneInfo(city.timezone) if city.timezone else _system_zone()
        except (ZoneInfoNotFoundError, ValueError):
            return _system_zone()

    def _forecasts(self, city: City, now: int) -> dict[int, SpotForecast]:
        oldest = now - self.cfg["window"]["max_age_hours"] * 3600
        out = {}
        for spot in self.store.spots(city.id):
            analysis = self.store.analysis(spot.id)
            if analysis and analysis.has_data and analysis.computed_at >= oldest:
                out[spot.id] = SpotForecast(
                    analysis.computed_at, analysis.hourly_risk, self.store.assessment(spot.id)
                )
        return out

    def _windows(self, city: City, date: str, now: int) -> list[PlanWindow]:
        tz = self.zone(city)
        raw = build_windows(self.plans.stops(city.id, date), self.store.spots(city.id), tz)
        forecasts = self._forecasts(city, now)
        return [
            judge(w, forecasts, now, self.horizon, self.simulations.get(w.key, 0) > now)
            for w in raw
        ]

    # --- reading and editing -----------------------------------------------------------------

    def view(self, date: str | None = None) -> PlanView:
        city, now = self._city(), int(self.clock())
        tz = self.zone(city)
        date = date or today(now, tz)
        return PlanView(
            date=date,
            timezone=str(tz),
            now=now,
            horizon_end=now + self.horizon,
            stops=self.plans.stops(city.id, date),
            windows=self._windows(city, date, now),
        )

    async def save_stop(self, data: StopInput, stop_id: int | None = None) -> PlanView:
        city = self._city()
        if stop_id is not None and not self.plans.stop(stop_id):
            raise PlanError(404, "No such stop")
        spot = self.store.spot(data.spot_id)
        if not spot or spot.city_id != city.id:
            raise PlanError(422, "Choose one of this city's spots")
        date = data.date or today(int(self.clock()), self.zone(city))
        self.plans.save_stop(city.id, date, data, spot.name, spot.latitude, spot.longitude, stop_id)
        await self.evaluate(int(self.clock()))
        return self.view(date)

    async def delete_stop(self, stop_id: int) -> PlanView:
        if not self.plans.delete_stop(stop_id):
            raise PlanError(404, "No such stop")
        await self.evaluate(int(self.clock()))
        return self.view()

    # --- the cross-check ---------------------------------------------------------------------

    async def evaluate(self, now: int) -> list[PlanAlert]:
        """Runs after every refresh and model result. Alerts once per window per wet spell."""
        city = self.store.current_city()
        raised: list[PlanAlert] = []
        if city:
            tz = self.zone(city)
            self.simulations = {k: t for k, t in self.simulations.items() if t > now}
            for w in self._windows(city, today(now, tz), now):
                if w.status in ("past", "later", "unknown"):
                    continue
                before = self.plans.was_wet(w.key)
                if w.wet and before is not True:
                    raised.append(
                        self._raise(w, "scheduled" if before is None else "shift", now, tz)
                    )
                self.plans.remember(w.key, w.wet, now)
            self.plans.forget_old(now)
        self.hub.publish("update", {"at": now})
        return raised

    def _raise(self, w: PlanWindow, kind: str, now: int, tz: tzinfo) -> PlanAlert:
        span = f"{at(w.start, tz)}–{at(w.end, tz)}"
        what = LEVEL_WORDS[w.level]
        if kind == "shift":
            title = f"Sudden shift: {w.title} turned wet"
            lead = f"Your {span} {'trip' if w.kind == 'leg' else 'stop'} was dry and now expects"
        else:
            title = f"Rain on your plan: {w.title}"
            lead = f"Your {span} {'trip' if w.kind == 'leg' else 'stop'} expects"
        body = f"{lead} {what} from {at(w.wet_from or w.start, tz)} ({SOURCE_WORDS[w.source]})."
        advice = self._advice(w)
        alert = self.plans.add_alert(
            PlanAlert(
                created_at=now,
                kind=kind,
                simulated=w.source == "simulated",
                window_key=w.key,
                title=title,
                body=f"{body} {advice}".strip(),
                level=w.level,
            )
        )
        self.hub.publish("alert", alert.model_dump())
        log.info("plan alert: %s", title)
        return alert

    def _advice(self, w: PlanWindow) -> str:
        if w.source == "simulated":
            return "This is a test alert."
        for spot_id in w.spot_ids:
            final = self.store.assessment(spot_id)
            if final and final.risk_level == w.level:
                return final.actionable_summary
        return ""

    async def simulate(self) -> PlanAlert:
        """Marks the next plan window wet for 15 minutes and runs the real cross-check."""
        city, now = self._city(), int(self.clock())
        tz = self.zone(city)
        windows = build_windows(
            self.plans.stops(city.id, today(now, tz)), self.store.spots(city.id), tz
        )
        target = next_window(windows, now)
        if not target:
            raise PlanError(409, "Add a stop later today to simulate a rain shift")
        self.simulations[target.key] = now + SIMULATION_SECONDS
        self.plans.remember(target.key, False, now)  # dry before, so this counts as a shift
        raised = [a for a in await self.evaluate(now) if a.window_key == target.key]
        if raised:
            return raised[0]
        # Beyond the nowcast window the check skips it, so raise the test alert directly.
        judged = target.model_copy(
            update={
                "status": "red",
                "level": "warning",
                "wet": True,
                "wet_from": target.start,
                "source": "simulated",
            }
        )
        self.plans.remember(target.key, True, now)
        return self._raise(judged, "shift", now, tz)

    def alerts(self, include_dismissed: bool = False, limit: int = 20) -> list[PlanAlert]:
        return self.plans.alerts(include_dismissed, limit)

    def dismiss(self, alert_id: int) -> None:
        if not self.plans.dismiss(alert_id):
            raise PlanError(404, "No such alert")


def _system_zone() -> tzinfo:
    """This computer's zone, for cities saved before time zones were stored."""
    return datetime.now().astimezone().tzinfo
