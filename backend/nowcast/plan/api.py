"""HTTP routes for the Movement Plan and its alerts, including the live alert stream."""

import asyncio
import contextlib

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from .hub import Hub
from .models import PlanAlert, PlanView, StopInput
from .service import PlanError, PlanService

KEEPALIVE_SECONDS = 15


def plan_router(plans: PlanService, hub: Hub) -> APIRouter:
    router = APIRouter()

    def call(fn, *args):
        try:
            return fn(*args)
        except PlanError as e:
            raise HTTPException(e.status, str(e)) from e

    async def acall(fn, *args):
        try:
            return await fn(*args)
        except PlanError as e:
            raise HTTPException(e.status, str(e)) from e

    @router.get("/api/plan")
    def get_plan(date: str | None = None) -> PlanView:
        return call(plans.view, date)

    @router.post("/api/plan/stops", status_code=201)
    async def add_stop(data: StopInput) -> PlanView:
        return await acall(plans.save_stop, data)

    @router.put("/api/plan/stops/{stop_id}")
    async def edit_stop(stop_id: int, data: StopInput) -> PlanView:
        return await acall(plans.save_stop, data, stop_id)

    @router.delete("/api/plan/stops/{stop_id}")
    async def delete_stop(stop_id: int) -> PlanView:
        return await acall(plans.delete_stop, stop_id)

    @router.post("/api/plan/simulate", status_code=201)
    async def simulate() -> PlanAlert:
        return await acall(plans.simulate)

    @router.get("/api/alerts")
    def alerts(include_dismissed: bool = False, limit: int = 20) -> list[PlanAlert]:
        return plans.alerts(include_dismissed, min(max(limit, 1), 200))

    @router.post("/api/alerts/{alert_id}/dismiss", status_code=204)
    def dismiss(alert_id: int) -> None:
        call(plans.dismiss, alert_id)

    @router.get("/api/alerts/stream")
    async def stream(request: Request) -> StreamingResponse:
        queue = hub.subscribe()

        async def events():
            try:
                yield "retry: 3000\n\n"
                while not await request.is_disconnected():
                    with contextlib.suppress(TimeoutError):
                        yield await asyncio.wait_for(queue.get(), KEEPALIVE_SECONDS)
                        continue
                    yield ": keepalive\n\n"
            finally:
                hub.unsubscribe(queue)

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return router
