"""Settings from .env (all optional) and engine thresholds from config/engine.toml."""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS = "ecmwf_ifs025,gfs_seamless,icon_seamless"
DEFAULT_SLMS = "qwen3:4b,llama3.2:3b,phi4-mini,gemma3:4b"


@dataclass
class OllamaModel:
    name: str
    weight: float = 1.0


@dataclass
class Settings:
    weatherapi_key: str = ""
    openweathermap_key: str = ""
    open_meteo_models: list[str] = field(default_factory=lambda: DEFAULT_MODELS.split(","))
    poll_minutes: float = 10
    spot_offset_km: float = 6
    ollama_url: str = "http://localhost:11434"
    ollama_models: list[OllamaModel] = field(default_factory=list)
    ollama_timeout_seconds: float = 90
    port: int = 8000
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
    return Settings(
        weatherapi_key=env("WEATHERAPI_KEY", "").strip(),
        openweathermap_key=env("OPENWEATHERMAP_KEY", "").strip(),
        open_meteo_models=_list(env("OPEN_METEO_MODELS", "") or DEFAULT_MODELS),
        poll_minutes=float(env("POLL_MINUTES", "") or 10),
        spot_offset_km=float(env("SPOT_OFFSET_KM", "") or 6),
        ollama_url=(env("OLLAMA_URL", "") or "http://localhost:11434").rstrip("/"),
        ollama_models=parse_models(env("OLLAMA_MODELS", DEFAULT_SLMS)),
        ollama_timeout_seconds=float(env("OLLAMA_TIMEOUT_SECONDS", "") or 90),
        port=int(env("NOWCAST_PORT", "") or 8000),
    )


def load_engine_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config" / "engine.toml", "rb") as f:
        return tomllib.load(f)
