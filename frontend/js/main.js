// Holds what the app knows, shows one view at a time, and keeps the map in step with it.
// Two modes share the window: the weather screen on top, and the map beneath it.
import { api } from "./api.js";
import { askCompass, watchCompass } from "./compass.js";
import { createBadges } from "./components/badge.js";
import { button, iconButton } from "./components/parts.js";
import { fill, h } from "./dom.js";
import { clock, headlineText } from "./format.js";
import { icon } from "./icons.js";
import { createLive } from "./live.js";
import { createLocator, trouble } from "./locate.js";
import { createMap } from "./map/index.js";
import { lineMetres, stretches } from "./nav.js";
import { announce, enableNotifications, enablePush } from "./notifications.js";
import { alertsView } from "./views/alerts.js";
import { driveView } from "./views/drive.js";
import { findView } from "./views/find.js";
import { exploreView } from "./views/explore.js";
import { editPlaceView, placeView, watchView } from "./views/place.js";
import { lookupView, placesView } from "./views/places.js";
import { routeView, tripView } from "./views/route.js";
import { weatherView } from "./views/weather.js";

const WEATHER_VIEWS = { home: weatherView, places: placesView, lookup: lookupView };
const SHARED_VIEWS = { alerts: alertsView, watch: watchView, editPlace: editPlaceView }; // open in whichever mode you are in
const MAP_VIEWS = { map: exploreView, find: findView, place: placeView, route: routeView, trip: tripView, drive: driveView };
const VIEWS = { ...WEATHER_VIEWS, ...SHARED_VIEWS, ...MAP_VIEWS };
const REOPENED = ["map", "place", "route", "drive"]; // what a reload returns to; a new visit starts at the weather
const LAST_VIEW = "nowcast.view", CHOSEN = "nowcast.place";
const POLL_MS = 60000, NOTICE_MS = 6000, HELP_MS = 14000, REVEAL_MS = 700, PERMISSION_WAIT_MS = 8000;
const MOVED_DEGREES = 0.002; // about 200 m: far enough to save where you are again
const REDRAW_METRES = 25; // the dot moves by itself; the rest of the screen waits for this much
const CLOSE_ZOOM = 15; // the location button comes closer first, and only then turns the map
const ROUGH_METRES = 3000; // a fix this vague came from the network, not from GPS
const LEAVE_MS = 300, ARRIVE_MS = 1400; // as long as the fades in styles/transitions.css
const DAYS_MS = 3600000, RETRY_MS = 60000, UNSAVED_SECONDS = 600;

const slot = Object.fromEntries([...document.querySelectorAll("[data-slot]")].map((el) => [el.dataset.slot, el]));
/** chosen: { id } of a saved place or { place } for another one, shown on the weather screen. */
const state = { server: null, position: null, chosen: {} };
let config = {}, trail = [], view = null, mode = null, opening = 0, mapReady = null, map = null, badges = null, snapshot = "", shownRain = "", drawn = null, noticeTimer, arriveTimer;

// --- moving between views ---

function go(name, params = {}, replace = false) {
  if (replace) trail.pop();
  trail.push({ name, params });
  open();
}
function back() {
  trail.pop();
  if (!trail.length) trail = [{ name: "home", params: {} }];
  open();
}
const WEATHER_ROOT = { name: "home", params: {} }, MAP_ROOT = { name: "map", params: {} };
/** The first screen of the current mode. */
function home() {
  trail = mode === "map" ? [WEATHER_ROOT, MAP_ROOT] : [WEATHER_ROOT];
  open();
}
function toWeather() {
  trail = [WEATHER_ROOT];
  open();
}
async function toMap() {
  trail = [WEATHER_ROOT, MAP_ROOT];
  await open();
  const place = current();
  if (trail.at(-1) !== MAP_ROOT) return;
  if (place?.role === "here" && live.track("follow", { zoom: 13, hold: 0 })) return;
  if (place) map.fly(place, 12);
}
const modeOf = (name) => (name in WEATHER_VIEWS ? "weather" : name in MAP_VIEWS ? "map" : (mode ?? "weather"));

/** Shows the top of the trail. Changing mode takes a moment: the old one fades out, then the new one in. */
async function open() {
  const mine = ++opening;
  view?.leave?.();
  view = null;
  const { name, params } = trail.at(-1), next = modeOf(name);
  if (next !== mode || document.body.dataset.leaving) {
    try { await changeMode(next, mine); } catch (e) { if (mine === opening) { document.body.removeAttribute("data-leaving"); say(e.message); toWeather(); } return; }
    if (mine !== opening) return;
  }
  document.body.dataset.view = name;
  view = VIEWS[name](app, params);
  const panel = mode === "map" ? slot.panel : slot.page;
  panel.replaceChildren(view.el);
  panel.scrollTop = 0;
  refresh();
  view.start?.();
  remember();
}
async function changeMode(next, mine) {
  const { body } = document;
  if (mode) {
    body.dataset.leaving = mode;
    await wait(LEAVE_MS);
  }
  if (next === "map") await mapReady;
  if (mine !== opening) return;
  mode = next;
  (next === "map" ? slot.page : slot.panel).replaceChildren();
  body.dataset.mode = body.dataset.arriving = next;
  body.removeAttribute("data-leaving");
  slot.weather.inert = next === "map";
  slot.map.inert = slot.chrome.inert = next !== "map";
  clearTimeout(arriveTimer);
  arriveTimer = setTimeout(() => body.removeAttribute("data-arriving"), ARRIVE_MS);
}
function remember() {
  const { name, params } = trail.findLast((t) => REOPENED.includes(t.name)) ?? {};
  if (name) sessionStorage.setItem(LAST_VIEW, JSON.stringify({ name, params }));
  else sessionStorage.removeItem(LAST_VIEW);
}

// --- the place on the weather screen ---

/** The chosen place with its forecast, else where you are, else the first saved place. */
function current() {
  const { chosen, server } = state;
  if (chosen.place) return { ...chosen.place, hours: [], timezone: kept.get(spot(chosen.place))?.found?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone, ...chosen.forecast };
  return server.places.find((p) => p.id === chosen.id) ?? server.places[0];
}
function choose(chosen) {
  state.chosen = chosen;
  if (chosen.id) localStorage.setItem(CHOSEN, chosen.id);
  if (chosen.place) loadChosen();
  toWeather();
}
function loadChosen() {
  const { chosen } = state;
  if (!chosen.place) return;
  api.forecast(chosen.place).then((f) => { if (state.chosen === chosen) { chosen.forecast = f; refresh(); } }, (e) => say(e.message));
}

const kept = new Map(), spot = ({ lat, lon }) => `${lat.toFixed(2)},${lon.toFixed(2)}`;
/** What is known now under `key`; asks for it when missing or old, and redraws once it arrives. */
function keep(key, ask, goodFor) {
  const entry = kept.get(key) ?? { due: 0 };
  if (Date.now() >= entry.due) {
    entry.due = Date.now() + RETRY_MS;
    kept.set(key, entry);
    ask().then((found) => { entry.found = found; entry.due = Date.now() + goodFor; refresh(); }, () => {});
  }
  return entry.found;
}
/** Ten days and the air for a place, or undefined until they are in. */
const days = (place) => keep(spot(place), () => api.days(place), DAYS_MS);
/** Where you are is called by the name of the area. */
const nameOf = (place) => (place.role === "here" && keep(`name ${spot(place)}`, () => api.reverse(place), Infinity)?.area) || place.name;

// --- drawing ---

let pressing = false, redrawing = false;
/** Redraws for a new position, about once a second: at most once a frame, and never under a finger,
 * or the button being pressed would be swapped for a new one and the press lost. */
function redraw() {
  if (redrawing) return;
  redrawing = true;
  requestAnimationFrame(() => { redrawing = pressing ? "waiting" : false; if (!pressing) refresh(); });
}
addEventListener("pointerdown", () => (pressing = true), true);
for (const end of ["pointerup", "pointercancel"]) addEventListener(end, () => {
  pressing = false;
  setTimeout(() => { if (redrawing === "waiting") { redrawing = false; refresh(); } }, 0); // after the click
}, true);

function refresh() {
  if (!state.server || !view) return;
  const current = view;
  current.update(state);
  if (view !== current) return; // it stepped aside for another view
  if (mode !== "map") return;
  slot.tools.hidden = slot.brand.hidden = !!view.full;
  drawHeadline();
  drawMap(view.map?.() ?? {});
}

/** One line over the map: the most pressing alert. Panels already showing a forecast speak for themselves. */
function drawHeadline() {
  const name = trail.at(-1).name;
  const alerts = state.server.alerts.toSorted((a, b) => b.headline.severity - a.headline.severity || a.headline.starts_at - b.headline.starts_at);
  const [first] = alerts;
  const quiet = state.server.places.find((p) => p.headline);
  const shown = first ?? (name === "map" && quiet && { headline: quiet.headline, label: quiet.name, subject: "place" });
  slot.headline.hidden = !shown || ["find", "drive", "alerts"].includes(name);
  if (slot.headline.hidden) return;
  fill(slot.headline, h("div", { class: "headline", "data-condition": shown.headline.kind },
    icon(shown.headline.kind),
    h("button", { class: "headline__text", type: "button", "data-focus": "headline", onclick: () => go("alerts") },
      h("strong", null, headlineText(shown.headline, shown.subject)), h("span", null, alerts.length > 1 ? `${shown.label}, and ${alerts.length - 1} more` : shown.label)),
    first && iconButton("close", "Dismiss", () => app.dismiss(first.id))));
}

const weather = (hour) => hour && { condition: hour.condition, temperature: hour.temperature, isDay: hour.is_day };

/** Weather appears only on saved or chosen places and along the route, never elsewhere. */
function drawMap({ places, extra, at = 0, pin, route, departure, stops, driver, keep, ghosts, hazards, cursor }) {
  slot.pin.hidden = !pin;
  if (keep) return;
  const list = [], spots = [];
  if (places) {
    const time = state.server.places[0]?.hours[at]?.at;
    for (const p of state.server.places.filter((p) => p.role !== "here")) {
      list.push({ key: `p${p.id}`, kind: "place", name: p.name, lat: p.lat, lon: p.lon, ...weather(p.hours[at]), link: { name: p.name, lat: p.lat, lon: p.lon }, onclick: () => trail.at(-1).params.id !== p.id && go("place", { id: p.id }) });
      spots.push([p.lat, p.lon]);
    }
    if (extra) { list.push({ key: "extra", kind: "place", name: extra.name, lat: extra.lat, lon: extra.lon, ...weather(extra.hours[at]) }); spots.push([extra.lat, extra.lon]); }
    drawRain([], spots, at ? time : 0);
  }
  if (route) {
    const samples = departure?.samples ?? [];
    samples.forEach((s, i) => {
      const index = route.samples[i], stop = route.stops.indexOf(index), [lat, lon] = route.points[index];
      if (s.badge && !(driver && index <= driver.index)) list.push({ key: `r${i}`, kind: stop < 0 ? "shift" : "stop", name: stops[stop]?.name, lat, lon, condition: s.condition, temperature: s.temperature, isDay: s.is_day });
    });
    drawRoad(route, samples);
    drawRain(route.points, [], departure?.at ?? 0);
    for (const x of hazards ?? []) list.push({ ...x, kind: "hazard", delay: route.delay });
    if (cursor) list.push({ key: "cursor", kind: "cursor", lat: cursor.lat, lon: cursor.lon });
  } else if (drawn) {
    drawn = null;
    map.road([]);
  }
  if (!route && !places) drawRain([], [], 0);
  drawExtras(route, ghosts ?? []);
  const me = live.spot ?? driver ?? state.position ?? state.server.places.find((p) => p.role === "here");
  const atStart = route && !driver && me && Math.hypot(me.lat - route.points[0][0], me.lon - route.points[0][1]) < 0.002;
  if (me && !atStart) list.push({ key: "me", kind: "me", lat: me.lat, lon: me.lon, onclick: () => toMe(!!driver), ...(places && !driver && { link: { name: "Your location", lat: me.lat, lon: me.lon } }) });
  badges(list);
}

let extras = "";
/** Traffic over the route and the other ways of travelling under it, redrawn only when changed. */
function drawExtras(route, ghosts) {
  const traffic = route?.traffic ?? [], key = JSON.stringify([traffic, ghosts.map((g) => [g.length, g[0], g.at(-1)])]);
  if (key === extras) return;
  extras = key;
  map.traffic(traffic);
  map.ghosts(ghosts);
}

const roadParts = (route, samples, upTo) =>
  samples.length ? stretches(route, samples, upTo) : [{ condition: "cloudy", points: route.points.slice(0, (upTo ?? route.points.length) + 1) }];

function drawRoad(route, samples) {
  const key = JSON.stringify(samples.map((s) => s.condition));
  if (drawn?.route === route && drawn.key === key) return;
  drawn = { route, key, revealing: drawn?.revealing };
  if (!drawn.revealing) map.road(roadParts(route, samples));
}

/** Draw a new route outward from its start, to show which way it runs. */
function revealRoad(animate = true) {
  drawn = null;
  if (!animate || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const mine = (drawn = { revealing: true }), start = performance.now();
  requestAnimationFrame(function frame(now) {
    if (!drawn?.revealing || (drawn !== mine && !drawn.route)) return;
    const { route, departure } = view.map?.() ?? {};
    if (!route) return;
    const share = Math.min(1, (now - start) / REVEAL_MS), eased = 1 - (1 - share) ** 3;
    const reach = route.metres.at(-1) * eased;
    map.road(roadParts(route, departure?.samples ?? [], share === 1 ? undefined : Math.max(1, route.metres.findIndex((m) => m >= reach))));
    if (share < 1) requestAnimationFrame(frame); else drawn.revealing = false;
  });
}

function drawRain(road, spots, at) {
  const key = JSON.stringify([road.length, road[0], road.at(-1), spots, at]);
  if (key === shownRain) return;
  shownRain = key;
  map.rain(road.length || spots.length ? { road, spots, at } : null);
}

// --- messages ---

function say(text, ms = NOTICE_MS) {
  clearTimeout(noticeTimer);
  slot.notice.textContent = text;
  slot.notice.hidden = !text;
  if (text) noticeTimer = setTimeout(() => (slot.notice.hidden = true), ms);
}
async function act(work) {
  document.body.toggleAttribute("data-busy", true);
  try { await work(); } catch (e) { say(e.message); } finally { document.body.toggleAttribute("data-busy", false); }
}

// --- staying up to date ---

let loading = null, stale = false;
/** Never runs twice at once, so an old answer can't replace a new one. */
function reload() {
  stale = true;
  loading ??= (async () => {
    try {
      while (stale) {
        stale = false;
        const { now, ...server } = await api.state();
        announce(server.alerts);
        const next = JSON.stringify(server);
        if (next === snapshot) continue;
        snapshot = next;
        state.server = server;
        refresh();
      }
    } finally { loading = null; }
  })();
  return loading;
}
let offline = false;
async function poll() {
  try {
    await reload();
    if (state.server.offline) { // no signal: the last weather this device saw, and when it was
      if (!offline) say(`No signal. Showing the weather from ${clock(state.server.saved_at, Intl.DateTimeFormat().resolvedOptions().timeZone)}.`);
      offline = true;
      return;
    }
    if (offline) { offline = false; say(""); }
    const { place, forecast } = state.chosen;
    if (place && !(Date.now() / 1000 - forecast?.updated_at < UNSAVED_SECONDS)) loadChosen();
  } catch (e) {
    if (!offline) say(e.message);
    offline = true;
  }
}

// --- a newer app ---

const APP = "nowcast-app";
/** "1.10.0" is newer than "1.9.2". */
const newer = (a, b) => {
  const [x, y] = [a, b].map((v) => v.split(".").map((n) => parseInt(n, 10) || 0));
  for (let i = 0; i < 3; i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) > (y[i] ?? 0);
  return false;
};
/** The Android and desktop apps open the site as ?app=android-0.1.2; the website updates by
 * itself, so only they are offered a newer download from GitHub. */
async function checkForUpdate() {
  if (window.NowcastApp) return; // the Android app asks by itself, with its own Update now window
  const given = new URLSearchParams(location.search).get("app");
  if (given) localStorage.setItem(APP, given);
  const [kind, version] = (given ?? localStorage.getItem(APP) ?? "").split("-");
  if (!version) return;
  const found = await api.release().catch(() => null);
  if (!found?.version || !newer(found.version, version)) return;
  state.update = { version: found.version, link: kind === "android" && found.apk ? found.apk : found.url };
  refresh();
}

// --- where you are ---

const wait = (ms) => new Promise((done) => setTimeout(done, ms));
let saved = null, saving = null, drawnAt = null;
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const live = createLive({
  map: () => map, visible: () => mode === "map" && !document.hidden, calm: () => calm.matches,
  onMode(next) {
    showTracking(next);
    if (view?.full) redraw(); // directions offer a way back to you
  },
});
const TRACKING = { follow: "Turn the map the way you're facing", heading: "Keep the map still while it follows you" };
function showTracking(next = live.mode) {
  const b = slot.tools.querySelector("[data-locate]");
  b.dataset.follow = next ?? "";
  b.title = TRACKING[next] ?? "Your location";
  b.setAttribute("aria-label", b.title);
}
/** Tapping your dot: the map comes back to you and stays with you. */
function toMe(driving) {
  if (live.track(driving ? "drive" : "follow")) return;
  const me = state.position ?? state.server.places.find((p) => p.role === "here");
  if (me) map.fly(me, 16);
}
const locator = createLocator({
  fallback: api.roughHere,
  onFix(position) {
    const first = !state.position;
    state.position = position;
    live.fix(position);
    if (first && position.accuracy > ROUGH_METRES) say(trouble("rough"), HELP_MS);
    if (first && trail.at(-1) === MAP_ROOT) live.track("follow", { zoom: 13, hold: 0 });
    if (!saved || Math.hypot(position.lat - saved.lat, position.lon - saved.lon) > MOVED_DEGREES) saveHere(position);
    if (first || lineMetres([[drawnAt.lat, drawnAt.lon], [position.lat, position.lon]]) > REDRAW_METRES) { drawnAt = position; redraw(); }
  },
  onState(next) {
    for (const b of document.querySelectorAll("[data-locate]")) b.dataset.state = next;
  },
});
/** Where you are becomes the "here" place: named after its area, with its own nowcast. */
function saveHere(position) {
  saved = position;
  saving = api.here(position.lat, position.lon).then(async (place) => {
    await reload();
    if (state.chosen.rough && place?.id) choose({ id: place.id }); // the real spot replaces the first-visit guess
    return place;
  }, (e) => { saved = null; say(e.message); return null; });
  return saving;
}
const secureAddress = () => (config.https_port && !window.isSecureContext ? `https://${location.hostname}:${config.https_port}${location.pathname}` : null);

/** The location button. Asks the browser, then shows where you are; or explains what to change.
 * On the map it follows you from then on, and pressing it again turns the map the way you face. */
async function findMe() {
  if (mode === "map" && live.mode) {
    if (live.mode === "heading") return live.north();
    if (map.view().zoom < CLOSE_ZOOM) return live.track("follow");
    askCompass();
    live.track("heading");
    if (live.facing == null) say("Start moving, and the map turns the way you're going.");
    return;
  }
  if (mode === "map" && locator.state === "on" && live.track("follow")) return; // already known, so no need to wait
  const { position, reason } = await locator.locate();
  if (position) {
    if (mode === "map") live.track("follow");
    const here = await saving;
    if (here?.id && mode !== "map") { state.chosen = { id: here.id }; localStorage.setItem(CHOSEN, here.id); refresh(); }
    return;
  }
  const base = fallbackPlace();
  if (base && mode === "map") map.fly(base, 13);
  say(`${trouble(reason, secureAddress())}${base ? ` Showing ${nameOf(base)} until then.` : ""}`, HELP_MS);
}
const locateButton = () => iconButton("locate", "Your location", findMe, { "data-locate": "", "data-state": locator.state, "data-focus": "locate" });
/** A first visit with nothing saved: show the weather around the connection's town right away,
 * without saving anything or asking for location. A real fix or a chosen place replaces it. */
async function preview() {
  const rough = await api.roughHere().catch(() => null);
  if (!rough || state.server.places.length || state.chosen.place || state.position) return;
  const named = await api.reverse(rough).catch(() => null);
  const name = named?.area || named?.name || rough.name || "Around you";
  if (state.server.places.length || state.chosen.place || state.position) return;
  choose({ place: { name, lat: rough.lat, lon: rough.lon }, rough: true });
}
/** Without a fix: home, else where you last were, else the first saved place. */
const fallbackPlace = () => { const { places } = state.server; return places.find((p) => p.role === "home") ?? places.find((p) => p.role === "here") ?? places[0]; };
/** Where things start from: the device, else the fallback. */
const basePlace = () => state.position ?? fallbackPlace();

const app = {
  api, state, current, choose, days, nameOf, toMap, toWeather, go, back, home, refresh, reload, act, say, fill, announce, revealRoad, locateButton, live, redraw,
  locate: findMe,
  watchPosition: (onMove) => locator.watch(onMove),
  /** Stops following the plan; saved trips and places stay as they are. */
  endPlan: () => act(async () => {
    await api.endPlan();
    await reload();
    say("Movement plan ended. Your saved trips and places are unchanged.");
    if (trail.at(-1).name === "drive") { home(); app.overview(); }
  }),
  get map() { return map; },
  overview() { const base = basePlace(); if (base) map.fly(base, 12); },
  startFor(target) {
    const from = state.server.places.find((p) => Math.hypot(p.lat - target.lat, p.lon - target.lon) > 0.002);
    return from && { name: from.name, lat: from.lat, lon: from.lon };
  },
  dismiss: (id) => act(async () => { await api.dismissAlert(id); await reload(); }),
  /** Ask, but don't wait forever for an answer. */
  allowNotifications: () => Promise.race([enableNotifications(), wait(PERMISSION_WAIT_MS)]),
};

// --- start ---

/** The compass button: there while the map is turned, its needle pointing north. */
function showNorth(bearing) {
  const b = slot.tools.querySelector("[data-north]");
  b.hidden = Math.abs(bearing) < 0.5;
  b.querySelector("g").setAttribute("transform", `rotate(${-bearing.toFixed(1)} 12 12)`);
}

/** The map edges hidden behind panels, measured from the part left free. */
function padding() {
  const all = slot.map.getBoundingClientRect(), free = slot.free.getBoundingClientRect();
  return { left: free.left - all.left, right: all.right - free.right, top: free.top - all.top, bottom: all.bottom - free.bottom };
}

async function loadMap(config) {
  const engine = await createMap(slot.map, config, {
    padding,
    onTurn: showNorth,
    onHands: live.hands,
    onMove: (center) => view?.onMove?.(center),
    onTap: (point) => (view?.onTap ? view.onTap(point) : ["map", "place"].includes(trail.at(-1).name) && go("find", { use: "open", point })),
  });
  map = { ...engine };
  // going to look at something else ends following
  for (const move of ["jump", "fit", "fly", "follow"]) map[move] = (...to) => { live.stop(); engine[move](...to); };
  badges = createBadges(map, { onLink: (from, to) => go("route", { stops: [from, to] }) });
  const base = current() ?? basePlace();
  if (base) map.jump(base, 12);
  addEventListener("resize", () => map.resize());
}

async function start() {
  fill(slot.brand, iconButton("weather", "Weather", toWeather), h("p", { class: "wordmark" }, "Nowcast"));
  fill(slot.tools, iconButton("bell", "Alerts", () => trail.at(-1).name !== "alerts" && go("alerts")), locateButton());
  slot.tools.prepend(iconButton("compass", "Turn the map north up", () => live.north() || map.north(), { "data-north": "", hidden: true }));
  watchCompass(live.compass);
  state.chosen = { id: +localStorage.getItem(CHOSEN) };
  [config] = await Promise.all([api.config(), reload()]);
  mapReady = loadMap(config);
  mapReady.catch(() => {}); // reported when the map is asked for
  trail = [WEATHER_ROOT];
  const last = JSON.parse(sessionStorage.getItem(LAST_VIEW) ?? "null");
  if (last && VIEWS[last.name]) {
    trail.push(MAP_ROOT);
    if (last.name !== "map") trail.push(last);
  }
  open();
  if (!state.server.places.length) preview();
  locator.resume().then(({ reason } = {}) => {
    // a saved "here" is only a guess until this visit finds you again
    if (reason && reason !== "insecure" && state.server.places.some((p) => p.role === "here")) say(`${trouble(reason, secureAddress())} Showing your last known location until then.`, HELP_MS);
    else if (reason === "insecure" && secureAddress()) say(trouble(reason, secureAddress()), HELP_MS);
  });
  api.live(poll);
  enablePush(); // already allowed: make sure the server still knows this device
  checkForUpdate();
  setInterval(() => !document.hidden && poll(), POLL_MS); // a hidden page saves the battery
  setInterval(() => !document.hidden && refresh(), POLL_MS / 2); // keeps "in 35 min" honest
  document.addEventListener("visibilitychange", () => !document.hidden && poll());
}

// Lets the phone install the app and open it with no signal. Browsers only allow it over https.
if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("sw.js").catch(() => {});

start().catch((e) => {
  document.body.dataset.mode = "weather";
  fill(slot.page, h("div", { class: "weather-page weather-page--stopped" }, h("p", { class: "hero__name" }, "Nowcast"), h("p", { role: "alert" }, e.message), button("Try again", () => location.reload(), true)));
});
