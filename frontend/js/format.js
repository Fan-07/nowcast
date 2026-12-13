// Pure helpers: formatting and shaping API data for display. No DOM access here.

const HOUR = 3600;
export const DASH = "—";

/** Clock time, in the city's time zone when one is given (falls back to this computer's). */
export function formatTime(epoch, timeZone) {
  if (epoch == null) return DASH;
  const options = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
  try {
    return new Date(epoch * 1000).toLocaleTimeString([], timeZone ? { ...options, timeZone } : options);
  } catch {
    return new Date(epoch * 1000).toLocaleTimeString([], options);
  }
}

export function formatEta(minutes) {
  if (minutes == null) return DASH;
  if (minutes <= 0) return "now";
  if (minutes < 60) return `in ${minutes} min`;
  const h = Math.floor(minutes / 60), m = minutes % 60;
  return m ? `in ${h} h ${m} min` : `in ${h} h`;
}

export function formatValue(value, unit = "", digits = 1) {
  if (value == null || Number.isNaN(value)) return DASH;
  const n = Number.isInteger(value) ? String(value) : value.toFixed(digits).replace(/\.0$/, "");
  return unit ? `${n}${unit === "%" ? "" : " "}${unit}` : n;
}

export function formatAgo(epoch, now = Date.now() / 1000) {
  if (epoch == null) return "never";
  const mins = Math.round((now - epoch) / 60);
  return mins < 1 ? "just now" : mins < 60 ? `${mins} min ago` : `${Math.round(mins / 60)} h ago`;
}

export function spotLabel(spot) {
  return spot.kind === "pin" ? `${spot.name} (pin)` : spot.name;
}

export function cityLabel(city) {
  return [city.name, city.admin1, city.country].filter(Boolean).join(", ");
}

/** The reading at t, or for coarser sources the one whose step contains t (as the server does). */
export function covering(series, t) {
  const step = (series.step_minutes ?? 60) * 60;
  return series.hourly.find((r) => r.valid_at - t >= 0 && r.valid_at - t < step) ?? null;
}

export const TABLE_FIELDS = [
  ["precipitation_probability", "Rain chance", "%", "rain_chance"],
  ["precipitation", "Rain", "mm/h", "rain"],
  ["wind_gusts_10m", "Gusts", "km/h", "gusts"],
  ["pressure", "Pressure", "hPa", "pressure"],
  ["cape", "CAPE", "J/kg", "cape"],
  ["temperature_2m", "Temp", "°C", null],
];

/** Rows of a source-by-hour table: one per source and field, with flagged cells marked. */
export function sourceTable(series, analysis) {
  const hours = (analysis?.consensus?.hours ?? []).map((h) => h.valid_at);
  const flagged = new Set(
    (analysis?.deltas ?? []).filter((d) => d.flagged).map((d) => `${d.series_key}|${d.signal}|${d.valid_at}`),
  );
  const rows = [];
  for (const s of series) {
    for (const [field, label, unit, signal] of TABLE_FIELDS) {
      const cells = hours.map((t) => {
        const r = covering(s, t);
        const value = r ? (field === "pressure" ? r.surface_pressure ?? r.pressure_msl : r[field]) : null;
        return { value, unit, flagged: signal != null && flagged.has(`${s.key}|${signal}|${t}`) };
      });
      if (cells.some((c) => c.value != null)) rows.push({ source: s.label, label, cells });
    }
  }
  return { hours, rows };
}

export function methodLabel(assessment) {
  if (!assessment) return DASH;
  if (assessment.method === "rules") return "Deterministic rules";
  const ok = assessment.runs.filter((r) => r.ok).length;
  return `Local models (${ok} of ${assessment.runs.length})`;
}

export const SIGNAL_NAMES = {
  pressure: "Pressure drop",
  rain: "Rain jump",
  rain_chance: "Rain chance jump",
  gusts: "Gust spike",
  cape: "CAPE surge",
};

export function describeWeather(code) {
  if (code == null) return "";
  const table = [
    [0, "Clear"], [2, "Partly cloudy"], [3, "Overcast"], [48, "Fog"], [55, "Drizzle"],
    [57, "Freezing drizzle"], [65, "Rain"], [67, "Freezing rain"], [77, "Snow"],
    [82, "Rain showers"], [86, "Snow showers"], [95, "Thunderstorm"], [99, "Thunderstorm, hail"],
  ];
  return (table.find(([limit]) => code <= limit) ?? [0, ""])[1];
}

/** Risk level -> weather status colour name used by badges. */
export function riskStatus(level) {
  return { clear: "green", watch: "amber", warning: "red", severe: "red" }[level] ?? "neutral";
}

export const WINDOW_STATUS_TEXT = {
  green: "Dry", amber: "Watch", red: "Wet", unknown: "No data yet", later: "Not in range yet", past: "Done",
};

export function windowBadge(status) {
  return { tone: ["green", "amber", "red"].includes(status) ? status : "neutral", text: WINDOW_STATUS_TEXT[status] ?? status };
}

/**
 * One pill per configured local model.
 * online: answered last round (or installed, before the first round); error: failed last round;
 * offline: Ollama unreachable or the model is not installed.
 */
export function modelPills(models) {
  if (!models?.enabled) return [];
  const installed = models.installed;
  const last = new Map((models.last_round?.models ?? []).map((m) => [m.model, m]));
  return models.configured.map((name) => {
    const run = last.get(name);
    const has = installed?.some((n) => n === name || n === `${name}:latest`);
    if (installed === null || (installed && !has)) {
      return { name, state: "offline", title: installed === null ? "Ollama is not running" : "Not installed in Ollama" };
    }
    if (run && !run.ok) return { name, state: "error", title: run.error };
    return { name, state: "online", title: run ? `Answered in ${run.seconds} s` : "Installed" };
  });
}

export function shiftText(shift) {
  return `${SIGNAL_NAMES[shift.signal] ?? shift.signal} ${formatValue(shift.change, shift.unit)} ${formatEta(shift.eta_minutes)}`;
}
