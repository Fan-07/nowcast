// The only file that talks to the server.

async function request(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new Error(typeof detail === "string" ? detail : `Request failed (${res.status})`);
  }
  return res.status === 204 ? null : res.json();
}

export const api = {
  status: () => request("GET", "/api/status"),
  searchCities: (q) => request("GET", `/api/cities/search?q=${encodeURIComponent(q)}`),
  cities: () => request("GET", "/api/cities"),
  city: () => request("GET", "/api/city"),
  selectCity: (choice) => request("PUT", "/api/city", choice),
  addPin: (pin) => request("POST", "/api/spots", pin),
  deleteSpot: (id) => request("DELETE", `/api/spots/${id}`),
  overview: () => request("GET", "/api/overview"),
  spot: (id) => request("GET", `/api/spots/${id}`),
  refresh: () => request("POST", "/api/refresh"),

  // Movement plan and alerts
  plan: () => request("GET", "/api/plan"),
  addStop: (stop) => request("POST", "/api/plan/stops", stop),
  editStop: (id, stop) => request("PUT", `/api/plan/stops/${id}`, stop),
  deleteStop: (id) => request("DELETE", `/api/plan/stops/${id}`),
  simulateShift: () => request("POST", "/api/plan/simulate"),
  alerts: () => request("GET", "/api/alerts"),
  dismissAlert: (id) => request("POST", `/api/alerts/${id}/dismiss`),
  /** Live alerts and update notices. Returns a function that closes the stream. */
  subscribe({ onAlert, onUpdate, onOpen, onError }) {
    const source = new EventSource("/api/alerts/stream");
    source.addEventListener("alert", (e) => onAlert(JSON.parse(e.data)));
    source.addEventListener("update", (e) => onUpdate(JSON.parse(e.data)));
    source.addEventListener("open", () => onOpen?.());
    source.addEventListener("error", () => onError?.());
    return () => source.close();
  },
};
