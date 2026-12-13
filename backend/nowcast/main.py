"""HTTP API and the static page. Run with `uv run nowcast`."""

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT, load_engine_config, load_settings
from .plan.api import plan_router
from .plan.hub import Hub
from .plan.service import PlanService
from .providers import geocode
from .providers.base import TIMEOUT
from .schema import City, CityChoice, PinRequest, ShiftDetected, Spot
from .service import NowcastService
from .store import Store

FRONTEND = ROOT / "frontend"


def create_app(service: NowcastService, poll: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await service.start(poll=poll)
        yield
        await service.stop()

    app = FastAPI(title="Nowcast", lifespan=lifespan)
    store = service.store
    hub = Hub()
    plans = PlanService(store, hub, service.cfg, service.clock)
    service.listeners.append(plans.evaluate)
    app.state.plans = plans
    app.include_router(plan_router(plans, hub))

    def current() -> City:
        city = store.current_city()
        if not city:
            raise HTTPException(409, "Choose a city first")
        return city

    @app.get("/api/status")
    def status() -> dict:
        return {
            "last_refresh": service.last_refresh,
            "last_error": service.last_error,
            "poll_minutes": service.settings.poll_minutes,
            "sources": service.aggregator.status,
            "models": {
                **service.pipeline.status,
                "configured": [m.name for m in service.settings.ollama_models],
            },
        }

    @app.get("/api/cities/search")
    async def search(q: str) -> list[CityChoice]:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                return await geocode.search(client, q)
        except httpx.HTTPError as e:
            raise HTTPException(502, f"City search is unavailable: {type(e).__name__}") from e

    @app.get("/api/cities")
    def cities() -> list[City]:
        return store.cities()

    @app.get("/api/city")
    def city() -> dict:
        c = store.current_city()
        return {"city": c, "spots": store.spots(c.id) if c else []}

    @app.put("/api/city")
    def select_city(choice: CityChoice) -> dict:
        c = store.select_city(choice, service.settings.spot_offset_km)
        service.request_refresh()
        return {"city": c, "spots": store.spots(c.id)}

    @app.post("/api/spots", status_code=201)
    def add_pin(pin: PinRequest) -> Spot:
        spot = store.add_pin(current().id, pin.name, pin.latitude, pin.longitude)
        service.request_refresh()
        return spot

    @app.delete("/api/spots/{spot_id}", status_code=204)
    def delete_spot(spot_id: int) -> None:
        if not store.delete_spot(spot_id):
            raise HTTPException(404, "No such spot")

    @app.get("/api/overview")
    def overview() -> dict:
        c = store.current_city()
        rows = []
        for spot in store.spots(c.id) if c else []:
            analysis, final = store.analysis(spot.id), store.assessment(spot.id)
            now = next((s.current for s in store.series(spot.id) if s.current), None)
            rows.append(
                {
                    "spot": spot,
                    "has_data": bool(analysis and analysis.has_data),
                    "assessment": final,
                    "consensus_score": analysis.consensus.consensus_score if analysis else None,
                    "active_events": len(store.active_events(spot.id)),
                    "shifts": store.active_events(spot.id),
                    "hourly_risk": analysis.hourly_risk if analysis else [],
                    "now": now,
                }
            )
        return {"city": c, "spots": rows}

    @app.get("/api/spots/{spot_id}")
    def spot_detail(spot_id: int) -> dict:
        spot = store.spot(spot_id)
        if not spot:
            raise HTTPException(404, "No such spot")
        return {
            "spot": spot,
            "series": store.series(spot_id),
            "analysis": store.analysis(spot_id),
            "assessment": store.assessment(spot_id),
            "events": store.events(spot_id=spot_id, limit=20),
        }

    @app.get("/api/events")
    def events(status: str | None = None, limit: int = 50) -> list[ShiftDetected]:
        return store.events(status=status, limit=min(max(limit, 1), 500))

    @app.post("/api/refresh")
    async def refresh() -> dict:
        """Fetches every source now and returns once the engine has run."""
        await service.refresh()
        return {"last_refresh": service.last_refresh}

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(FRONTEND / "index.html")

    @app.middleware("http")
    async def revalidate(request, call_next):
        """The page is local and changes with the code: always check for a newer copy."""
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    app.mount("/", StaticFiles(directory=FRONTEND), name="frontend")
    return app


def run() -> None:
    import uvicorn

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = load_settings()
    service = NowcastService(settings, Store(settings.db_path), load_engine_config())
    print(f"Nowcast running at http://localhost:{settings.port}")
    uvicorn.run(create_app(service), host="127.0.0.1", port=settings.port, log_level="warning")
