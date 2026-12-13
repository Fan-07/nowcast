// Data to words. No DOM, no fetching.
export const nowSeconds = () => Math.floor(Date.now() / 1000);

const time = (options) => (t, timeZone) => new Intl.DateTimeFormat("en-US", { hour12: true, timeZone, ...options }).format(t * 1000).replace(/\s/g, " ");
/** "11:03 PM" */
export const clock = time({ hour: "numeric", minute: "2-digit" });
const hourOnly = time({ hour: "numeric" });
/** "11 PM". Where clocks run a half or quarter hour off, the nearest whole hour. */
export function hourName(t, timeZone) {
  const minutes = +new Intl.DateTimeFormat("en-US", { minute: "numeric", timeZone }).format(t * 1000);
  return hourOnly(t + (minutes >= 30 ? 60 - minutes : -minutes) * 60, timeZone);
}
/** "17:00" as stored to "5:00 PM" as read */
export const clockText = (stored) => clock(Date.parse(`2000-01-01T${stored}:00Z`) / 1000, "UTC");

const dayKey = (t, timeZone) => new Date(t * 1000).toLocaleDateString("en-CA", { timeZone });

/** "5:00 PM", or "Mon 8:30 AM" when that is not today. */
export function when(t, timeZone, now = nowSeconds()) {
  if (dayKey(t, timeZone) === dayKey(now, timeZone)) return clock(t, timeZone);
  return `${new Date(t * 1000).toLocaleDateString("en-GB", { weekday: "short", timeZone })} ${clock(t, timeZone)}`;
}

/** The row for today, and "Today", "Sun", "12/13" for each day. */
export const today = (days, now = nowSeconds()) => days?.findLast((d) => d.at <= now);
export const dayName = (t, timeZone, now = nowSeconds()) => (dayKey(t, timeZone) === dayKey(now, timeZone) ? "Today" : new Date(t * 1000).toLocaleDateString("en-US", { weekday: "short", timeZone }));
export const dayDate = (t, timeZone) => new Date(t * 1000).toLocaleDateString("en-US", { month: "numeric", day: "numeric", timeZone });

const step = (limits, words) => (v) => words[limits.findIndex((l) => v <= l)] ?? words.at(-1);
export const uvWord = step([2, 5, 7, 10], ["Low", "Moderate", "High", "Very high", "Extreme"]);
export const airWord = step([50, 100, 150, 200, 300], ["Good", "Moderate", "Poor for sensitive groups", "Unhealthy", "Very unhealthy", "Hazardous"]);
export const humidityWord = step([30, 60], ["Dry", "Comfortable", "Humid"]);
export const pressureWord = step([1005, 1020], ["Low", "Normal", "High"]);
export const visibilityWord = step([1, 4, 10], ["Very poor", "Poor", "Moderate", "Good"]);

export const degrees = (v) => (v == null ? "–" : `${Math.round(v).toString().replace("-", "−")}°`);

export function duration(seconds) {
  const min = Math.max(1, Math.round(seconds / 60));
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} hr${min % 60 ? ` ${min % 60} min` : ""}`;
}

export function distance(metres) {
  if (metres < 1000) return `${Math.max(10, Math.round(metres / (metres < 100 ? 10 : 50)) * (metres < 100 ? 10 : 50))} m`;
  return `${metres < 10000 ? (metres / 1000).toFixed(1) : Math.round(metres / 1000)} km`;
}

/** "now", "in 35 min", "in 90 min", "in 3 hours" */
export function until(t, now = nowSeconds()) {
  const min = Math.round((t - now) / 60);
  if (min < 3) return "now";
  if (min < 15) return `in ${min} min`;
  const rounded = Math.round(min / 5) * 5;
  if (rounded < 110) return `in ${rounded} min`;
  const hours = Math.round(min / 30) / 2;
  return `in ${hours} hours`;
}

export const CONDITIONS = {
  clear: "Clear", partly: "Partly cloudy", cloudy: "Cloudy", fog: "Fog", wind: "Strong wind",
  rain: "Rain", heavy_rain: "Heavy rain", snow: "Snow", storm: "Thunderstorms",
};
export const conditionName = (condition, isDay = true) => (condition === "clear" && isDay ? "Sunny" : CONDITIONS[condition]);

const RANK = { wind: 1, rain: 1, snow: 2, heavy_rain: 2, storm: 3 };
export const rank = (condition) => RANK[condition] ?? 0;

/** Ways of travelling, as the mode bar names them. */
export const MODES = { drive: "Car", bicycle: "Cycle", walk: "Walk" };

/** The sentence for a headline. subject: "place:3", "trip:1", "watch:2", "plan", "route" or "test". */
export function headlineText(h, subject = "", now = nowSeconds()) {
  const what = h.kind === "cloudy" ? "Heavy cloud cover" : CONDITIONS[h.kind];
  if (h.phase === "lasting") return `${what} for the next few hours`;
  if (h.phase === "ending") return `${what} easing ${until(h.ends_at, now)}`;
  if (/^(trip|route|plan)/.test(subject)) return `${what} along your route ${until(h.starts_at, now)}`;
  return h.kind === "cloudy" ? `${what} ${until(h.starts_at, now)}` : `${what} starting ${until(h.starts_at, now)}`;
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
/** "0123456" to "Every day", "01234" to "Weekdays", "02" to "Mon, Wed". */
export function dayList(days) {
  const sorted = [...days].sort().join("");
  return { "0123456": "Every day", "01234": "Weekdays", "56": "Weekends" }[sorted] ?? [...sorted].map((d) => DAYS[d]).join(", ");
}

const COMPASS = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"];
export const compass = (deg) => COMPASS[Math.round(deg / 45) % 8];
