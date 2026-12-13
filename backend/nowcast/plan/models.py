"""Shapes for the Daily Movement Plan and its alerts."""

from typing import Literal

from pydantic import BaseModel, Field

from ..schema import RiskLevel

# green = dry, amber = watch, red = warning or worse; unknown = no data for its spots yet;
# later = beyond the nowcast window; past = already over.
WindowStatus = Literal["green", "amber", "red", "unknown", "later", "past"]
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"
DATE = r"^\d{4}-\d{2}-\d{2}$"


class StopInput(BaseModel):
    time: str = Field(pattern=TIME)  # local time in the city, HH:MM
    label: str = Field(default="", max_length=60)
    spot_id: int
    stay_minutes: int = Field(default=60, ge=5, le=720)
    date: str | None = Field(default=None, pattern=DATE)  # today in the city when omitted


class PlanStop(BaseModel):
    id: int
    city_id: int
    date: str
    time: str
    label: str
    spot_id: int | None
    place: str  # the spot's name when the stop was saved
    latitude: float
    longitude: float
    stay_minutes: int


class PlanWindow(BaseModel):
    key: str
    kind: Literal["stop", "leg"]
    title: str
    start: int
    end: int
    stop_ids: list[int]
    spot_ids: list[int]  # the tracked spots checked for this window
    status: WindowStatus
    level: RiskLevel | None = None
    wet: bool = False
    wet_from: int | None = None
    source: Literal["rules", "ensemble", "simulated"] | None = None


class PlanAlert(BaseModel):
    id: int | None = None
    created_at: int
    kind: Literal["scheduled", "shift"]  # already wet when first checked / dry turned wet
    simulated: bool = False
    window_key: str
    title: str
    body: str
    level: RiskLevel
    dismissed: bool = False


class PlanView(BaseModel):
    date: str
    timezone: str
    now: int
    horizon_end: int
    stops: list[PlanStop]
    windows: list[PlanWindow]
