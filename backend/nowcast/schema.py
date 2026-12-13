"""The canonical shapes. Every source, model, engine result and assessment uses these.

All times are UTC epoch seconds. Units: degrees C, mm/h, %, hPa, km/h, J/kg, metres.
"""

from typing import Literal

from pydantic import BaseModel, Field

RiskLevel = Literal["clear", "watch", "warning", "severe"]
RISK_ORDER: list[RiskLevel] = ["clear", "watch", "warning", "severe"]


# --- Ingestion -------------------------------------------------------------------------------


class Reading(BaseModel):
    """One moment. Rain amounts are per hour, averaged over the step ending at valid_at."""

    valid_at: int
    temperature_2m: float | None = None
    precipitation: float | None = None
    precipitation_probability: float | None = None
    rain: float | None = None
    showers: float | None = None
    surface_pressure: float | None = None
    pressure_msl: float | None = None  # for sources that only report sea-level pressure
    wind_speed_10m: float | None = None
    wind_gusts_10m: float | None = None
    cape: float | None = None
    weather_code: int | None = None  # WMO code
    visibility: float | None = None

    @property
    def pressure(self) -> float | None:
        """Surface pressure where given, else sea level. Consistent within one source."""
        return self.surface_pressure if self.surface_pressure is not None else self.pressure_msl


class Series(BaseModel):
    """Everything one source or model says about one spot, from one fetch."""

    key: str  # provider:model, unique per spot
    provider: str  # open_meteo | weatherapi | openweathermap
    model: str
    label: str  # short display name: ECMWF, GFS, ICON, WeatherAPI, OpenWeatherMap
    spot_id: int
    fetched_at: int
    step_minutes: int = 60  # spacing of `hourly` (OpenWeatherMap's free forecast is 3-hourly)
    current: Reading | None = None
    minutely_15: list[Reading] = []
    hourly: list[Reading] = []


# --- Places ----------------------------------------------------------------------------------


class City(BaseModel):
    id: int
    name: str
    country: str = ""
    admin1: str = ""
    timezone: str = ""  # IANA name; empty for cities saved before time zones were stored
    latitude: float
    longitude: float


class CityChoice(BaseModel):
    name: str = Field(min_length=1)
    country: str = ""
    admin1: str = ""
    timezone: str = ""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class Spot(BaseModel):
    id: int
    city_id: int
    name: str
    kind: Literal["auto", "pin"]
    latitude: float
    longitude: float


class PinRequest(BaseModel):
    name: str = ""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


# --- Engine ----------------------------------------------------------------------------------


class Delta(BaseModel):
    series_key: str
    label: str
    signal: str  # pressure | rain | rain_chance | gusts | cape
    unit: str
    window_hours: int  # 1 or 2
    valid_at: int  # the change ends here
    lead_minutes: int
    before: float | None
    after: float | None
    change: float | None  # None when either end is missing; never interpolated
    flagged: bool = False


class ComponentAgreement(BaseModel):
    agreement: int  # 0-100
    spread: float  # largest pairwise gap
    values: dict[str, float]  # label -> value


class HourConsensus(BaseModel):
    valid_at: int
    lead_minutes: int
    score: int | None  # None when fewer than two sources give rain data
    breakdown: dict[str, ComponentAgreement] = {}


class Consensus(BaseModel):
    consensus_score: int | None  # the weakest hour in the window
    sources: list[str] = []
    hours: list[HourConsensus] = []


class ConflictSide(BaseModel):
    label: str
    provider: str
    value: float


class Conflict(BaseModel):
    signal: str
    unit: str
    valid_at: int
    lead_minutes: int
    high: list[ConflictSide]
    low: list[ConflictSide]
    text: str


class ModelShift(BaseModel):
    series_key: str
    label: str
    change: float
    expected_at: int


class ShiftDetected(BaseModel):
    type: Literal["ShiftDetected"] = "ShiftDetected"
    id: int | None = None
    spot_id: int
    signal: str
    unit: str
    window_hours: int
    change: float  # the largest change any agreeing model shows
    expected_at: int  # the earliest time any agreeing model crosses the threshold
    eta_minutes: int
    models_agree: list[ModelShift]
    models_disagree: list[str]  # labels of sources that have the data but do not cross
    status: Literal["active", "passed", "cleared"] = "active"
    first_detected_at: int
    updated_at: int


class Assessment(BaseModel):
    """The advisory shape shared by the rules, each local model and the ensemble."""

    risk_level: RiskLevel
    shift_eta_minutes: int | None = Field(default=None, ge=0)
    rain_probability_adjusted: int = Field(ge=0, le=100)
    source_discrepancy_note: str = Field(min_length=1)
    actionable_summary: str = Field(min_length=1)


class HourRisk(BaseModel):
    valid_at: int  # the hour ending here
    lead_minutes: int
    level: RiskLevel  # the rules' level for this hour, all sources combined


class SpotAnalysis(BaseModel):
    spot_id: int
    computed_at: int
    has_data: bool
    deltas: list[Delta] = []
    consensus: Consensus = Consensus(consensus_score=None)
    conflicts: list[Conflict] = []
    shifts: list[ShiftDetected] = []
    rules: Assessment | None = None
    hourly_risk: list[HourRisk] = []


# --- Local models ----------------------------------------------------------------------------


class ModelRun(BaseModel):
    model: str
    weight: float
    ok: bool
    seconds: float
    error: str | None = None
    answer: Assessment | None = None


class FinalAssessment(Assessment):
    method: Literal["rules", "ensemble"]
    computed_at: int  # the analysis this assessment belongs to
    runs: list[ModelRun] = []
