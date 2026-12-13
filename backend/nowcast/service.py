"""Ties it together: fetch -> analyse -> store -> events -> rules now -> local models later."""

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable

from .aggregator import Aggregator, build_providers
from .config import Settings
from .engine.analysis import analyse_spot
from .engine.events import reconcile
from .schema import FinalAssessment, Spot
from .slm.facts import build_facts, chance_range
from .slm.pipeline import Job, ModelPipeline
from .store import Store

log = logging.getLogger(__name__)


class NowcastService:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        cfg: dict,
        aggregator: Aggregator | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.settings = settings
        self.store = store
        self.cfg = cfg
        self.clock = clock
        self.aggregator = aggregator or Aggregator(
            build_providers(settings), cfg["window"]["max_age_hours"]
        )
        self.pipeline = ModelPipeline(settings, self._on_model_result, self._is_current)
        self.last_refresh: int | None = None
        self.last_error: str | None = None
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []
        # Called with the current time after every refresh and every model result.
        self.listeners: list[Callable[[int], Awaitable[None]]] = []
        if city := store.current_city():
            for spot in store.spots(city.id):
                self.aggregator.seed(store.series(spot.id))

    # --- lifecycle ---------------------------------------------------------------------------

    async def start(self, poll: bool = True) -> None:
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

    def request_refresh(self) -> None:
        """Refresh as soon as possible, e.g. after the city or the pins change."""
        self._wake.set()

    async def _poll(self) -> None:
        while True:
            self._wake.clear()
            try:
                await self.refresh()
            except Exception as e:
                self.last_error = str(e)[:200]
                log.exception("refresh failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), self.settings.poll_minutes * 60)

    # --- one cycle ---------------------------------------------------------------------------

    def active_spots(self) -> list[Spot]:
        city = self.store.current_city()
        return self.store.spots(city.id) if city else []

    async def refresh(self) -> None:
        async with self._lock:
            spots = self.active_spots()
            if not spots:
                return
            now = int(self.clock())
            data = await self.aggregator.refresh(spots, now)
            for spot in spots:
                series = data.get(spot.id, [])
                self.store.save_series(series)
                self._analyse(spot, series, now)
            self.last_refresh, self.last_error = now, None
        await self.pipeline.probe()
        await self._notify(now)

    async def _notify(self, now: int) -> None:
        for listener in self.listeners:
            try:
                await listener(now)
            except Exception:
                log.exception("listener failed")

    def _analyse(self, spot: Spot, series: list, now: int) -> None:
        analysis = analyse_spot(spot.id, series, now, self.cfg)
        self.store.save_analysis(analysis)
        changes = reconcile(self.store.active_events(spot.id), analysis.shifts, now)
        for event in changes.created + changes.updated + changes.expired:
            self.store.save_event(event)
        if not analysis.has_data:
            return
        self.store.save_assessment(
            spot.id,
            FinalAssessment(**analysis.rules.model_dump(), method="rules", computed_at=now),
        )
        self.pipeline.submit(
            Job(
                spot_id=spot.id,
                computed_at=now,
                facts=build_facts(spot.name, series, analysis, now, self.cfg),
                rules=analysis.rules,
                chance_range=chance_range(series, now, self.cfg),
                urgent=changes.fired,
            )
        )

    # --- local model results -----------------------------------------------------------------

    def _is_current(self, job: Job) -> bool:
        analysis = self.store.analysis(job.spot_id)
        return analysis is not None and analysis.computed_at == job.computed_at

    async def _on_model_result(self, job: Job, final: FinalAssessment) -> None:
        self.store.save_assessment(job.spot_id, final)
        await self._notify(int(self.clock()))
