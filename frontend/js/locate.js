// Where the device is. Asks when the page opens (unless location is blocked) and whenever the
// location button is pressed, then keeps following for as long as the page is open.

const ASK = { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 };
// Computers without GPS are often slow to give a precise fix, so a timed-out precise ask is
// followed by one rough ask (Wi-Fi or network based) that may reuse a recent position.
const ROUGH = { enableHighAccuracy: false, timeout: 20000, maximumAge: 300000 };
// As often as the device has one: about once a second with GPS. live.js fills in the rest.
const FOLLOW = { enableHighAccuracy: true, maximumAge: 0 };
const VAGUE_METRES = 100, VAGUE_MS = 10000;

/** What went wrong, and what to do about it. `secure` is the https address, when there is one. */
export function trouble(reason, secure) {
  if (reason === "rough") return "Your browser only knows roughly where you are, so this may be a few kilometres off. A phone with GPS on is more precise.";
  switch (reason) {
    case "insecure":
      return secure
        ? `Browsers only share location over a secure connection. Open ${secure} on this device, then press the location button.`
        : "Browsers only share location over a secure connection, and this address isn't one.";
    case "denied":
      return "Location is blocked for this page. Open the site settings (the icon left of the address), set Location to Allow, then press the location button again.";
    case "unavailable":
      return "Your device can't tell where it is right now. Turn on location services in its settings, then press the location button again.";
    case "timeout":
      return "Finding you took too long. Press the location button to try again, ideally with Wi-Fi or GPS on.";
    default:
      return "This browser can't share a location. Search for a place instead.";
  }
}

const REASONS = { 1: "denied", 2: "unavailable", 3: "timeout" };
const toPosition = ({ coords: c }) => ({ lat: c.latitude, lon: c.longitude, accuracy: c.accuracy, speed: c.speed ?? null, heading: c.heading ?? null, at: Date.now() });
/** A network guess that comes right after a good GPS fix would throw you across town. */
export const vague = (last, next) => !!last && next.at - last.at < VAGUE_MS && next.accuracy > VAGUE_METRES && next.accuracy > 4 * last.accuracy;

/**
 * onFix(position) runs on every new position; onState(state) on every change of state:
 * "idle", "asking", "on" (following), "blocked" or "failed".
 * fallback(), when given, is asked for a rough { lat, lon, accuracy } when the browser cannot
 * find the device (not when location is blocked); it resolves to null when it cannot either.
 */
export function createLocator({ onFix, onState, fallback }) {
  let state = "idle", watching = null, asking = null, last = null;
  const listeners = new Set();
  const set = (next) => { if (next !== state) onState((state = next)); };
  const fixed = (p) => {
    const position = toPosition(p);
    if (vague(last, position)) return last;
    last = position;
    onFix(position);
    listeners.forEach((listen) => listen(position));
    return position;
  };

  function follow() {
    if (watching != null) return;
    watching = navigator.geolocation.watchPosition(fixed, (e) => {
      if (e.code !== 1) return; // a lost fix comes back on its own
      stopFollowing();
      set("blocked");
    }, FOLLOW);
  }
  function stopFollowing() {
    if (watching != null) navigator.geolocation.clearWatch(watching);
    watching = null;
  }

  // Some phones stop reporting to a page that was away, so ask afresh when it comes back.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || watching == null) return;
    stopFollowing();
    follow();
  });

  /** "granted", "prompt", "denied", or "unknown" where the browser won't say. */
  async function permission() {
    try { return (await navigator.permissions.query({ name: "geolocation" })).state; } catch { return "unknown"; }
  }

  /** One fresh position. Resolves to { position } or { reason }. */
  function locate() {
    if (!window.isSecureContext) return Promise.resolve({ reason: "insecure" });
    if (!navigator.geolocation) return Promise.resolve({ reason: "unsupported" });
    asking ??= new Promise((done) => {
      set("asking");
      const found = (p) => { asking = null; set("on"); follow(); done({ position: fixed(p) }); };
      const failed = (e) => { asking = null; const reason = REASONS[e.code] ?? "unavailable"; set(reason === "denied" ? "blocked" : "failed"); done({ reason }); };
      // Last resort: where the internet connection is. Following keeps trying for a real fix.
      const guess = async (e) => {
        const position = await fallback?.().catch(() => null);
        if (!position) return failed(e);
        asking = null; set("on"); follow(); done({ position: fixed({ coords: { latitude: position.lat, longitude: position.lon, accuracy: position.accuracy } }) });
      };
      navigator.geolocation.getCurrentPosition(found,
        (e) => (e.code === 1 ? failed(e) : navigator.geolocation.getCurrentPosition(found, guess, ROUGH)),
        ASK);
    });
    return asking;
  }

  /** At start: ask (the browser shows its question if it has not been answered yet), unless
   * location is blocked; and notice when that changes. Resolves like locate(). */
  async function resume() {
    if (!window.isSecureContext || !navigator.geolocation) return { reason: !window.isSecureContext ? "insecure" : "unsupported" };
    const now = await permission();
    if (now === "denied") set("blocked");
    navigator.permissions?.query({ name: "geolocation" }).then((status) => {
      status.onchange = () => (status.state === "granted" ? locate() : status.state === "denied" && (stopFollowing(), set("blocked")));
    }, () => {});
    return now === "denied" ? { reason: "denied" } : locate();
  }

  return {
    locate, resume, permission,
    get state() { return state; },
    /** Calls `listen` with every new position until the returned function is called. */
    watch(listen) {
      listeners.add(listen);
      if (state === "on") follow(); else locate();
      return () => listeners.delete(listen);
    },
  };
}
