"""HTTP API and the static page. Run with `uv run nowcast`."""

import asyncio
import logging
import re
import secrets
import shutil
import socket
import subprocess
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi import Path as UrlPart
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints, field_validator

from . import push, tunnel
from .config import ROOT, load_engine_config, load_settings
from .devices import COOKIE as DEVICE_COOKIE
from .devices import VALID as VALID_DEVICE
from .devices import Current, Devices
from .devices import TooMany as TooManyDevices
from .devices import current as current_device
from .devices import new_id as new_device_id
from .errors import NoRoute, NotFound, PlaceLimit
from .providers.base import SourceError
from .providers.google import GoogleMaps
from .providers.ip_location import locate_ip
from .providers.releases import latest as latest_release
from .schema import ShiftDetected
from .service import NowcastService
from .store import Store

FRONTEND = ROOT / "frontend"
HEARTBEAT_SECONDS = 20
log = logging.getLogger("nowcast.api")

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lon = Annotated[float, Field(ge=-180, le=180)]
Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
Days = Annotated[str, Field(pattern=r"^[0-6]{1,7}$")]
Role = Literal["", "home", "work"]
Mode = Literal["drive", "bicycle", "walk"]
SESSION = r"^[A-Za-z0-9_-]{0,64}$"
# Nobody's own: the weather at a point, search, roads, radar. Hosted, the shared hub answers.
SHARED = ("/api/config", "/api/radar", "/api/search", "/api/reverse", "/api/forecast",
          "/api/days", "/api/here/rough", "/api/route", "/api/rain/", "/api/release")  # fmt: skip
WRITES = ("POST", "PUT", "PATCH", "DELETE")


class Point(BaseModel):
    lat: Lat
    lon: Lon


class PlaceIn(Point):
    name: Name
    role: Role = ""


class PlaceEdit(BaseModel):
    name: Name
    role: Role = ""


class Stop(Point):
    name: Name


class RouteIn(BaseModel):
    stops: list[Stop] = Field(min_length=2, max_length=7)


class RouteAsk(RouteIn):
    around: int | None = None
    mode: Mode = "drive"


class TripIn(RouteIn):
    name: Name
    depart: Clock
    days: Days = "0123456"
    mode: Mode = "drive"


class PlanIn(RouteIn):
    name: Name
    mode: Mode = "drive"


class PlanStops(BaseModel):
    """What is left of a plan. Fewer than two stops ends it."""

    stops: list[Stop] = Field(max_length=7)


class WatchIn(BaseModel):
    place_id: int
    kind: Literal["any", "rain", "storm", "snow", "wind", "cloud"]
    start: Clock
    finish: Clock
    days: Days = "0123456"

    @field_validator("finish")
    @classmethod
    def some_length(cls, v, info):
        if v == info.data.get("start"):
            raise ValueError("a window needs a different end")
        return v


class PushKeys(BaseModel):
    p256dh: Annotated[str, StringConstraints(min_length=10, max_length=200)]
    auth: Annotated[str, StringConstraints(min_length=10, max_length=100)]


ANDROID_PACKAGE = "io.github.fan07.nowcast"  # android/app/build.gradle

# The push services browsers use. The server posts to the address a page gives it, so it only
# accepts these: anything else would let a page make the server call wherever it likes.
PUSH_HOSTS = re.compile(
    r"^https://(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com"
    r"|[a-z0-9.-]+\.push\.apple\.com|[a-z0-9.-]+\.notify\.windows\.com)/"
)


class PushIn(BaseModel):
    endpoint: Annotated[str, StringConstraints(pattern=PUSH_HOSTS.pattern, max_length=1000)]
    keys: PushKeys


class PushOff(BaseModel):
    endpoint: Annotated[str, StringConstraints(max_length=1000)]


def create_app(target: NowcastService | Devices, poll: bool = True) -> FastAPI:
    """One service at home; one per device when hosted (see devices.py)."""
    devices = target if isinstance(target, Devices) else Devices.only(target)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await devices.start(poll=poll)
        yield
        await devices.stop()

    app = FastAPI(title="Nowcast", lifespan=lifespan)
    # Phones on mobile data: the state the page polls shrinks about 6x, the page's own files too.
    # Live updates (text/event-stream) are left alone so they still arrive at once.
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    settings = devices.base
    service = Current()  # the calling device's own service, inside a request

    @app.middleware("http")
    async def device(request: Request, call_next):
        """Hosted: shared lookups go to the hub; a device is made the first time it saves
        something. Until then it reads the hub's empty state, so no visit leaves a file."""
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        mine = request.cookies.get(DEVICE_COOKIE, "")
        mine = mine if VALID_DEVICE.match(mine) else ""
        fresh = False
        if devices.single or path.startswith(SHARED):
            target = devices.hub
        elif found := devices.known(mine):
            target = found
        elif request.method in WRITES:
            fresh, mine = True, mine or new_device_id()
            try:
                target = await devices.get(mine)
            except TooManyDevices:
                return JSONResponse({"detail": "Nowcast is full right now. Try again later."}, 503)
        else:
            target = devices.hub
        current_device.set(target)
        response = await call_next(request)
        if fresh:
            secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
            response.set_cookie(
                DEVICE_COOKIE, mine, max_age=400 * 86400, httponly=True, samesite="lax",
                secure=secure,
            )  # fmt: skip
        return response

    @app.exception_handler(NotFound)
    async def not_found(_: Request, e: NotFound):
        return JSONResponse({"detail": f"That {e} no longer exists."}, 404)

    @app.exception_handler(PlaceLimit)
    async def limit(_: Request, e: PlaceLimit):
        return JSONResponse({"detail": f"You can save up to {e} places. Remove one first."}, 409)

    @app.exception_handler(NoRoute)
    async def no_route(_: Request, e: NoRoute):
        return JSONResponse({"detail": "No road connects these places."}, 404)

    @app.exception_handler(SourceError)
    async def source_failed(request: Request, e: SourceError):
        log.warning("%s: an outside service %s", request.url.path, e)  # the page stays plain
        return JSONResponse({"detail": "Can't get that right now. Try again in a minute."}, 502)

    # --- diagnostics (not shown on the page) -------------------------------------------------

    @app.get("/api/status")
    def status() -> dict:
        return {
            "last_refresh": service.last_refresh,
            "last_fetch": max((s["at"] or 0 for s in service.aggregator.status.values()), default=0)
            or None,
            "last_error": service.last_error,
            "poll_minutes": settings.poll_minutes,
            "map": "google" if settings.google_key else "open",
            "sources": service.aggregator.status,
            "models": {
                **service.pipeline.status,
                "configured": [m.name for m in settings.ollama_models],
            },
        }

    @app.get("/api/events")
    def events(status: str | None = None, limit: int = 50) -> list[ShiftDetected]:
        return service.store.events(status=status, limit=min(max(limit, 1), 500))

    # --- the page ----------------------------------------------------------------------------

    @app.get("/.well-known/assetlinks.json")
    def asset_links() -> list:
        """Tells Android the Nowcast app and this site belong together, so the app shows the site
        full screen with no browser bar, and its alerts as the app's own."""
        return [
            {
                "relation": ["delegate_permission/common.handle_all_urls"],
                "target": {
                    "namespace": "android_app",
                    "package_name": ANDROID_PACKAGE,
                    "sha256_cert_fingerprints": list(settings.android_certs),
                },
            }
        ]

    @app.get("/api/config")
    def config() -> dict:
        """What the page needs to draw its map. The browser key is public by design."""
        google = bool(settings.google_key)
        return {
            "map": "google" if google else "open",
            "rain_tiles": google,
            "key": settings.google_browser_key if google else "",
            "https_port": settings.https_port,
        }

    @app.get("/api/push/key")
    def push_key() -> dict:
        return {"key": service.push.key}

    @app.post("/api/push", status_code=204)
    def push_on(body: PushIn) -> None:
        service.store.add_push(body.endpoint, body.keys.model_dump(), service.now())

    @app.post("/api/push/off", status_code=204)
    def push_off(body: PushOff) -> None:
        service.store.remove_push(body.endpoint)

    @app.get("/api/radar")
    async def live_radar() -> dict:
        return await service.radar()

    @app.get("/api/state")
    def state() -> dict:
        return service.state()

    @app.get("/api/alerts")
    def alerts() -> list[dict]:
        """The open alerts as the phone words them: the Android app checks this in the background."""
        now = service.now()
        return [push.message(a, now) for a in service.store.open_alerts(now)]

    @app.get("/api/search")
    async def search(
        q: Annotated[str, Query(min_length=2, max_length=120)],
        lat: Lat | None = None,
        lon: Lon | None = None,
        session: Annotated[str, Query(pattern=SESSION)] = "",
    ):
        near = (lat, lon) if lat is not None and lon is not None else None
        return await service.maps.search(q, near, session)

    @app.get("/api/search/{ref}")
    async def resolve(
        ref: Annotated[str, UrlPart(pattern=r"^[A-Za-z0-9_-]{1,300}$")],
        session: Annotated[str, Query(pattern=SESSION)] = "",
    ):
        return await service.maps.resolve(ref, session)

    @app.get("/api/reverse")
    async def reverse(lat: Lat, lon: Lon):
        found = await service.maps.reverse(lat, lon)
        return found or {"name": f"{lat:.4f}, {lon:.4f}", "detail": "", "area": ""}

    @app.get("/api/forecast")
    async def forecast(lat: Lat, lon: Lon):
        return await service.forecast(lat, lon)

    @app.get("/api/days")
    async def days(lat: Lat, lon: Lon):
        return await service.days(lat, lon)

    @app.get("/api/here/rough")
    async def rough_here(
        request: Request,
        tz: Annotated[str, Query(max_length=64, pattern=r"^[A-Za-z0-9_+/-]*$")] = "",
    ):
        """Where the internet connection is, for when the browser cannot find the device.
        Behind a host's proxy (Render) the connection is the proxy's, so its note of the
        original address comes first. A made-up note only misplaces the one who sent it."""
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        ip = forwarded or (request.client.host if request.client else None)
        return await locate_ip(service.client, ip, tz)

    @app.get("/api/release")
    async def release():
        """The newest app on GitHub: {version, url, apk}. The apps offer it when it is newer."""
        return await latest_release(service.client, settings.releases)

    @app.put("/api/here")
    async def here(body: Point):
        return await service.locate(body.lat, body.lon)

    @app.post("/api/places", status_code=201)
    async def add_place(body: PlaceIn):
        return await service.add_place(**body.model_dump())

    @app.patch("/api/places/{place_id}")
    def edit_place(place_id: int, body: PlaceEdit):
        return service.update_place(place_id, **body.model_dump())

    @app.delete("/api/places/{place_id}", status_code=204)
    def remove_place(place_id: int) -> None:
        service.remove_place(place_id)

    @app.post("/api/route")
    async def route(body: RouteAsk):
        return await service.route(**body.model_dump())

    @app.post("/api/route/modes")
    async def route_modes(body: RouteIn):
        return await service.modes(body.model_dump()["stops"])

    # --- the movement plan being followed now
    @app.post("/api/plan", status_code=201)
    async def start_plan(body: PlanIn):
        return await service.start_plan(**body.model_dump())

    @app.put("/api/plan")
    async def change_plan(body: PlanStops):
        return await service.change_plan(body.model_dump()["stops"])

    @app.delete("/api/plan", status_code=204)
    def end_plan() -> None:
        service.end_plan()

    @app.post("/api/trips", status_code=201)
    async def add_trip(body: TripIn):
        return await service.save_trip(None, body.model_dump())

    @app.put("/api/trips/{trip_id}")
    async def edit_trip(trip_id: int, body: TripIn):
        return await service.save_trip(trip_id, body.model_dump())

    @app.delete("/api/trips/{trip_id}", status_code=204)
    def remove_trip(trip_id: int) -> None:
        service.remove_trip(trip_id)

    @app.post("/api/watches", status_code=201)
    def add_watch(body: WatchIn):
        return service.add_watch(**body.model_dump())

    @app.delete("/api/watches/{watch_id}", status_code=204)
    def remove_watch(watch_id: int) -> None:
        service.remove_watch(watch_id)

    @app.post("/api/alerts/test", status_code=204)
    def test_alert() -> None:
        service.watcher.test()

    @app.post("/api/alerts/{alert_id}/dismiss", status_code=204)
    def dismiss(alert_id: int) -> None:
        service.watcher.dismiss(alert_id)

    @app.get("/api/rain/{z}/{x}/{y}")
    async def rain(
        z: Annotated[int, UrlPart(ge=0, le=16)],
        x: Annotated[int, UrlPart(ge=0)],
        y: Annotated[int, UrlPart(ge=0)],
        at: int = 0,
    ):
        if not isinstance(service.maps, GoogleMaps):
            raise HTTPException(404)
        image = await service.maps.rain_tile(z, x, y, at, service.now())
        return Response(image, media_type="image/png", headers={"Cache-Control": "max-age=600"})

    @app.post("/api/refresh")
    async def refresh() -> dict:
        """Fetches every source now and returns once the engine has run. At most once a
        minute: the free sources have daily limits, and the answer would not change."""
        if not service.last_refresh or service.now() - service.last_refresh >= 60:
            await service.refresh()
        return {"last_refresh": service.last_refresh}

    @app.get("/api/live")
    async def live(request: Request):
        """Server-Sent Events: a message whenever something the page shows has changed."""
        updates = service.live  # this device's, held on to for the life of the stream
        queue = updates.subscribe()

        async def stream():
            try:
                yield "data: {}\n\n"
                while not await request.is_disconnected():
                    try:
                        yield await asyncio.wait_for(queue.get(), HEARTBEAT_SECONDS)
                    except TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                updates.unsubscribe(queue)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(FRONTEND / "index.html")

    key = tunnel.passcode(settings) if settings.tunnel else ""

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """Through the tunnel, only a browser that has been given the passcode gets in."""
        if not key or not tunnel.through_tunnel(request.headers, request.url.hostname or ""):
            return await call_next(request)
        if secrets.compare_digest(request.cookies.get(tunnel.COOKIE, ""), key):
            return await call_next(request)
        if secrets.compare_digest(request.query_params.get("key", ""), key):
            back = RedirectResponse(request.url.path, status_code=303)
            back.set_cookie(
                tunnel.COOKIE, key, max_age=400 * 86400, httponly=True, secure=True,
                samesite="lax",
            )  # fmt: skip
            return back
        return HTMLResponse(LOCKED, status_code=401)

    @app.middleware("http")
    async def revalidate(request, call_next):
        """The page is local and changes with the code: always check for a newer copy."""
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    app.mount("/", StaticFiles(directory=FRONTEND), name="frontend")
    return app


def lan_address() -> str | None:
    """This machine's address on the local network. Nothing is sent: UDP connect only picks a route."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # a documentation address; never reached
            return probe.getsockname()[0]
        except OSError:
            return None


def addresses(settings, https: bool) -> list[str]:
    """Where to open the app: this computer first, then other devices on the network."""
    ip = None
    if settings.host not in ("127.0.0.1", "localhost", "::1"):
        ip = settings.host if settings.host not in ("0.0.0.0", "::") else lan_address()
    out = [f"http://localhost:{settings.port}"]
    if ip:
        out.append(
            f"https://{ip}:{settings.https_port}" if https else f"http://{ip}:{settings.port}"
        )
    return out


def certificate(settings) -> tuple[str, str] | None:
    """The configured certificate, or a self-signed one for this machine's current addresses.

    Made again when the network address changes. None when HTTPS is off or openssl is missing.
    """
    if not settings.https_port:
        return None
    if settings.cert_file and settings.key_file:
        return settings.cert_file, settings.key_file
    openssl = shutil.which("openssl")
    if not openssl:
        return None
    folder = settings.db_path.parent
    cert, key, names = folder / "cert.pem", folder / "key.pem", folder / "cert-names.txt"
    wanted = ",".join(
        ["DNS:localhost", "IP:127.0.0.1"] + ([f"IP:{ip}"] if (ip := lan_address()) else [])
    )
    if not (cert.exists() and key.exists() and names.exists() and names.read_text() == wanted):
        folder.mkdir(parents=True, exist_ok=True)
        made = subprocess.run(
            [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "825",
             "-subj", "/CN=Nowcast", "-addext", f"subjectAltName={wanted}",
             "-keyout", str(key), "-out", str(cert)],
            check=False, capture_output=True,
        )  # fmt: skip
        if made.returncode:
            log.warning("could not make a certificate; serving http only")
            return None
        names.write_text(wanted)
    return str(cert), str(key)


async def serve(app: FastAPI, settings, tls: tuple[str, str] | None) -> None:
    """Plain http on the main port, and https on a second one when there is a certificate."""
    import uvicorn

    servers = [
        uvicorn.Server(uvicorn.Config(app, settings.host, settings.port, log_level="warning"))
    ]
    if tls:
        secure = uvicorn.Config(
            app, settings.host, settings.https_port, log_level="warning", lifespan="off",
            ssl_certfile=tls[0], ssl_keyfile=tls[1],
        )  # fmt: skip
        servers.append(uvicorn.Server(secure))
    jobs = [s.serve() for s in servers]
    if settings.tunnel:
        jobs.append(announce_tunnel(settings))
    await asyncio.gather(*jobs)


async def announce_tunnel(settings) -> None:
    opened = await tunnel.open_tunnel(settings.port)
    if not opened:
        return
    proc, url = opened
    print(f"Anywhere, on your phone (open this once): {url}/?key={tunnel.passcode(settings)}")
    print("  The address is new each time Nowcast starts.")
    try:
        await proc.wait()
    finally:
        if proc.returncode is None:
            proc.kill()


LOCKED = """<!doctype html><meta name="viewport" content="width=device-width"><title>Nowcast</title>
<p>Nowcast is private. Open the link the laptop printed when it started (the one ending in ?key=).</p>
"""


def run() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = load_settings()
    if settings.devices:
        service = Devices.hosted(settings, load_engine_config())  # its own shared client
    else:
        service = NowcastService(settings, Store(settings.db_path), load_engine_config())
    tls = certificate(settings)
    here, *network = addresses(settings, bool(tls))
    print(f"Nowcast running at {here}")
    for url in network:
        print(f"On your phone (same Wi-Fi): {url}")
    if tls and network:
        print("  The first time, your browser warns about the certificate: choose to continue.")
    asyncio.run(serve(create_app(service), settings, tls))
