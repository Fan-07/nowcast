// The only file that talks to the backend.
let stream, onLive, saved = false;

async function call(path, method = "GET", body) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach Nowcast right now. Check your connection, then try again.");
  }
  // Hosted, a device gets its own space the first time it saves something; listen there from now on.
  if (method !== "GET" && response.ok && !saved && stream) {
    saved = true;
    listen();
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : "That didn't work. Check what you entered.");
  }
  return data;
}

const query = (values) => new URLSearchParams(Object.entries(values).filter(([, v]) => v != null && v !== "")).toString();
const stopsOf = (stops) => stops.map(({ name, lat, lon }) => ({ name, lat, lon }));

export const api = {
  config: () => call("/config"),
  state: () => call("/state"),
  search: (q, near, session) => call(`/search?${query({ q, lat: near?.lat, lon: near?.lon, session })}`),
  resolve: (ref, session) => call(`/search/${encodeURIComponent(ref)}?${query({ session })}`),
  reverse: ({ lat, lon }) => call(`/reverse?${query({ lat, lon })}`),
  // the time zone is a last-resort guess the server can use when every lookup fails
  roughHere: () => call(`/here/rough?${query({ tz: Intl.DateTimeFormat().resolvedOptions().timeZone })}`),
  forecast: ({ lat, lon }) => call(`/forecast?${query({ lat, lon })}`),
  days: ({ lat, lon }) => call(`/days?${query({ lat, lon })}`),
  here: (lat, lon) => call("/here", "PUT", { lat, lon }),
  addPlace: ({ name, lat, lon, role = "" }) => call("/places", "POST", { name, lat, lon, role }),
  editPlace: (id, name, role) => call(`/places/${id}`, "PATCH", { name, role }),
  removePlace: (id) => call(`/places/${id}`, "DELETE"),
  route: (stops, around, mode = "drive") => call("/route", "POST", { stops: stopsOf(stops), around, mode }),
  /** Car, bike and on foot: how long, how far and the weather, leaving now. */
  modes: (stops) => call("/route/modes", "POST", { stops: stopsOf(stops) }),
  saveTrip: (id, trip) => call(id ? `/trips/${id}` : "/trips", id ? "PUT" : "POST", { ...trip, stops: stopsOf(trip.stops) }),
  removeTrip: (id) => call(`/trips/${id}`, "DELETE"),
  // the movement plan being followed now
  startPlan: ({ name, stops, mode }) => call("/plan", "POST", { name, stops: stopsOf(stops), mode }),
  changePlan: (stops) => call("/plan", "PUT", { stops: stopsOf(stops) }),
  endPlan: () => call("/plan", "DELETE"),
  addWatch: (watch) => call("/watches", "POST", watch),
  removeWatch: (id) => call(`/watches/${id}`, "DELETE"),
  dismissAlert: (id) => call(`/alerts/${id}/dismiss`, "POST"),
  testAlert: () => call("/alerts/test", "POST"),
  pushKey: () => call("/push/key"),
  pushOn: ({ endpoint, keys }) => call("/push", "POST", { endpoint, keys }),
  /** The newest weather-radar picture: { tiles, at, max_zoom, credit }, or { tiles: "" }. */
  radar: () => call("/radar"),
  rainTile: (z, x, y, at) => `/api/rain/${z}/${x}/${y}?${query({ at })}`,
  /** Runs onChange the moment the server has something new. Reconnects by itself. */
  live: (onChange) => { onLive = onChange; listen(); },
};

function listen() {
  stream?.close();
  stream = new EventSource("/api/live");
  stream.onmessage = onLive;
}
