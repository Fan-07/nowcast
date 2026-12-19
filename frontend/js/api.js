// The only file that talks to the backend.
let stream, onLive, saved = false;

// With no signal the app still opens and keeps guiding a trip: the last good answers to these are
// kept on the device, and handed back marked { offline: true, saved_at } when the network is gone.
const KEPT = "nowcast-kept:", TRIP = "nowcast-trip";
const keep = (key, data) => { try { localStorage.setItem(key, JSON.stringify({ data, saved_at: Date.now() / 1000 })); } catch { /* full: skip */ } };
const kept = (key) => { try { const k = JSON.parse(localStorage.getItem(key)); return k && { ...k.data, offline: true, saved_at: k.saved_at }; } catch { return null; } };
async function keptCall(path) {
  try {
    const data = await call(path);
    keep(KEPT + path, data);
    return data;
  } catch (e) {
    if (!e.offline) throw e;
    return kept(KEPT + path) ?? Promise.reject(e);
  }
}
/** The same trip: where it ends and how you travel, not where it starts (that moves as you go). */
const tripKey = (stops, mode) => { const end = stops.at(-1); return `${mode}:${end.lat.toFixed(4)},${end.lon.toFixed(4)}`; };

async function call(path, method = "GET", body) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw Object.assign(new Error("Can't reach Nowcast right now. Check your connection, then try again."), { offline: true });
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
  config: () => keptCall("/config"),
  state: () => keptCall("/state"),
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
  /** A route to follow: the network's when there is one, else the one saved for this trip. */
  async tripRoute(stops, mode = "drive") {
    try {
      const route = await api.route(stops, undefined, mode);
      keep(TRIP, { key: tripKey(stops, mode), route });
      return route;
    } catch (e) {
      const saved = e.offline && kept(TRIP);
      if (saved?.key === tripKey(stops, mode)) return { ...saved.route, offline: true, saved_at: saved.saved_at };
      throw e;
    }
  },
  /** Asks the app's offline helper to keep the map along this road, for when the signal goes. */
  keepMap(points) { navigator.serviceWorker?.ready.then((w) => w.active?.postMessage({ type: "keep-map", points }), () => {}); },
  /** The newest app on GitHub: { version, url, apk }. */
  release: () => call("/release"),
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
