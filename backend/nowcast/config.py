"""Settings from .env (all optional) and engine thresholds from config/engine.toml."""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS = "ecmwf_ifs025,gfs_seamless,icon_seamless"
# One small model: fits a 4 GB laptop GPU or plain RAM. Optional; nothing waits for it.
DEFAULT_SLMS = "qwen3:1.7b"


@dataclass
class OllamaModel:
    name: str
    weight: float = 1.0


@dataclass
class Settings:
    google_key: str = ""  # stays on this machine: weather, routes, places
    google_browser_key: str = ""  # sent to the page: draws the map
    photon_url: str = "https://photon.komoot.io"
    osrm_url: str = "https://router.project-osrm.org"
    osrm_bike_url: str = "https://routing.openstreetmap.de/routed-bike"
    osrm_foot_url: str = "https://routing.openstreetmap.de/routed-foot"
    max_places: int = 12
    devices: bool = False  # hosted: each phone or computer gets its own places and alerts
    max_devices: int = 500
    radar: bool = True  # live rain radar on the map (RainViewer, no key)
    weatherapi_key: str = ""
    openweathermap_key: str = ""
    open_meteo_models: list[str] = field(default_factory=lambda: DEFAULT_MODELS.split(","))
    poll_minutes: float = 10
    ollama_url: str = "http://localhost:11434"
    ollama_models: list[OllamaModel] = field(default_factory=list)
    ollama_timeout_seconds: float = 90
    host: str = "0.0.0.0"  # every network interface, so phones on the same Wi-Fi can open it
    port: int = 8000
    https_port: int = 8443  # 0 turns HTTPS off. Phones need it for location and notifications.
    cert_file: str = ""  # empty: a self-signed certificate is made in data/ when openssl exists
    key_file: str = ""
    tunnel: bool = False  # a public https address through Cloudflare, for the phone away from home
    passcode: str = ""  # asked once of anyone coming through the tunnel; made up when empty
    contact: str = "https://fan-07.github.io"  # given to push services with each alert
    vapid_key: str = ""  # the push signing key; empty: made once and kept in data/vapid.pem
    # SHA-256 fingerprints of the keys the Android app is signed with (public, not secrets). The
    # site lists them at /.well-known/assetlinks.json so the app opens without a browser bar.
    android_certs: tuple[str, ...] = (
        "4D:B9:50:A0:13:06:B9:B5:B5:5C:EB:8B:8B:92:E5:75:D8:2D:61:5D:55:9A:F5:13:7A:9D:77:32:C5:2B:34:A5",
    )
    releases: str = "Fan-07/nowcast"  # the GitHub repo the apps check for a newer version
    db_path: Path = ROOT / "data" / "nowcast.db"
    engine_path: Path = ROOT / "config" / "engine.toml"


def parse_models(text: str) -> list[OllamaModel]:
    out = []
    for item in (part.strip() for part in text.split(",")):
        if not item:
            continue
        name, _, weight = item.partition("=")
        try:
            w = float(weight) if weight else 1.0
        except ValueError:
            w = 1.0
        out.append(OllamaModel(name.strip(), w if w > 0 else 1.0))
    return out


def _list(text: str) -> list[str]:
    return [p.strip() for p in text.split(",") if p.strip()]


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    env = os.environ.get
    google = env("GOOGLE_MAPS_API_KEY", "").strip()
    return Settings(
        google_key=google,
        google_browser_key=env("GOOGLE_MAPS_BROWSER_KEY", "").strip() or google,
        photon_url=(env("PHOTON_URL", "") or Settings.photon_url).rstrip("/"),
        osrm_url=(env("OSRM_URL", "") or Settings.osrm_url).rstrip("/"),
        osrm_bike_url=(env("OSRM_BIKE_URL", "") or Settings.osrm_bike_url).rstrip("/"),
        osrm_foot_url=(env("OSRM_FOOT_URL", "") or Settings.osrm_foot_url).rstrip("/"),
        max_places=int(env("MAX_PLACES", "") or 12),
        devices=env("NOWCAST_DEVICES", "").strip().lower() in ("on", "1", "true", "yes"),
        max_devices=int(env("MAX_DEVICES", "") or 500),
        radar=env("RADAR", "on").strip().lower() not in ("off", "0", "false", "no"),
        weatherapi_key=env("WEATHERAPI_KEY", "").strip(),
        openweathermap_key=env("OPENWEATHERMAP_KEY", "").strip(),
        open_meteo_models=_list(env("OPEN_METEO_MODELS", "") or DEFAULT_MODELS),
        poll_minutes=float(env("POLL_MINUTES", "") or 10),
        ollama_url=(env("OLLAMA_URL", "") or "http://localhost:11434").rstrip("/"),
        ollama_models=parse_models(env("OLLAMA_MODELS", DEFAULT_SLMS)),
        ollama_timeout_seconds=float(env("OLLAMA_TIMEOUT_SECONDS", "") or 90),
        host=env("NOWCAST_HOST", "").strip() or "0.0.0.0",
        port=int(env("NOWCAST_PORT", "") or env("PORT", "") or 8000),  # PORT: Render, Fly
        https_port=int(env("NOWCAST_HTTPS_PORT", "") or 8443),
        cert_file=env("NOWCAST_CERT", "").strip(),
        key_file=env("NOWCAST_KEY", "").strip(),
        tunnel=env("NOWCAST_TUNNEL", "").strip().lower() in ("on", "1", "true", "yes"),
        passcode=env("NOWCAST_PASSCODE", "").strip(),
        contact=env("NOWCAST_CONTACT", "").strip() or Settings.contact,
        vapid_key=env("NOWCAST_VAPID_KEY", "").strip(),
        android_certs=tuple(_list(env("NOWCAST_ANDROID_CERTS", ""))) or Settings.android_certs,
        releases=env("NOWCAST_RELEASES", "").strip() or Settings.releases,
    )


def load_engine_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config" / "engine.toml", "rb") as f:
        return tomllib.load(f)
