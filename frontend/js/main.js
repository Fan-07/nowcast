// Holds what the app knows, shows one view at a time, and keeps the map in step with it.
import { api } from "./api.js";
import { createBadges } from "./components/badge.js";
import { iconButton } from "./components/parts.js";
import { fill, h } from "./dom.js";
import { headlineText } from "./format.js";
import { icon } from "./icons.js";
import { createMap } from "./map/index.js";
import { stretches } from "./nav.js";
import { announce, enableNotifications } from "./notifications.js";
import { alertsView } from "./views/alerts.js";
import { driveView } from "./views/drive.js";
import { findView } from "./views/find.js";
import { homeView } from "./views/home.js";
import { editPlaceView, placeView, watchView } from "./views/place.js";
import { routeView, tripView } from "./views/route.js";

const VIEWS = { home: homeView, find: findView, place: placeView, editPlace: editPlaceView, watch: watchView, route: routeView, trip: tripView, drive: driveView, alerts: alertsView };
const REOPENED = ["place", "route", "drive"]; // what a reload returns to
const LAST_VIEW = "nowcast.view";
const POLL_MS = 60000, NOTICE_MS = 6000, REVEAL_MS = 700, PERMISSION_WAIT_MS = 8000, LOCATION_WAIT_MS = 6000;

const slot = Object.fromEntries([...document.querySelectorAll("[data-slot]")].map((el) => [el.dataset.slot, el]));
const state = { server: null, position: null };
let trail = [], view = null, map = null, badges = null, snapshot = "", shownRain = "", drawn = null, noticeTimer;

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
function home() {
  trail = [{ name: "home", params: {} }];
  open();
}
function open() {
  view?.leave?.();
  const { name, params } = trail.at(-1);
  document.body.dataset.view = name;
  view = VIEWS[name](app, params);
  slot.panel.replaceChildren(view.el);
  slot.panel.scrollTop = 0;
  refresh();
  view.start?.();
  remember();
}
function remember() {
  const last = trail.findLast((t) => REOPENED.includes(t.name));
  const { name, params } = last ?? {};
  if (last && trail.at(-1).name !== "home") localStorage.setItem(LAST_VIEW, JSON.stringify({ name, params }));
  else localStorage.removeItem(LAST_VIEW);
}

// --- drawing ---

function refresh() {
  if (!state.server || !view) return;
  const current = view;
  current.update(state);
  if (view !== current) return; // it stepped aside for another view
  slot.tools.hidden = !!view.full;
  drawHeadline();
  if (map) drawMap(view.map?.() ?? {});
}

/** One line over the map: the most pressing alert. Panels already showing a forecast speak for themselves. */
function drawHeadline() {
  const name = trail.at(-1).name;
  const alerts = state.server.alerts.toSorted((a, b) => b.headline.severity - a.headline.severity || a.headline.starts_at - b.headline.starts_at);
  const [first] = alerts;
  const quiet = state.server.places.find((p) => p.headline);
  const shown = first ?? (name === "home" && quiet && { headline: quiet.headline, label: quiet.name, subject: "place" });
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
function drawMap({ places, extra, at = 0, pin, route, departure, stops, driver, keep }) {
  slot.pin.hidden = !pin;
  if (keep) return;
  const list = [], spots = [];
  if (places) {
    const time = state.server.places[0]?.hours[at]?.at;
    for (const p of state.server.places.filter((p) => p.role !== "here")) {
      list.push({ key: `p${p.id}`, kind: "place", name: p.name, lat: p.lat, lon: p.lon, ...weather(p.hours[at]), onclick: () => trail.at(-1).params.id !== p.id && go("place", { id: p.id }) });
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
  } else if (drawn) {
    drawn = null;
    map.road([]);
  }
  if (!route && !places) drawRain([], [], 0);
  const me = driver ?? state.position ?? state.server.places.find((p) => p.role === "here");
  const atStart = route && !driver && me && Math.hypot(me.lat - route.points[0][0], me.lon - route.points[0][1]) < 0.002;
  if (me && !atStart) list.push({ key: "me", kind: "me", lat: me.lat, lon: me.lon });
  badges(list);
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

function say(text) {
  clearTimeout(noticeTimer);
  slot.notice.textContent = text;
  slot.notice.hidden = !text;
  if (text) noticeTimer = setTimeout(() => (slot.notice.hidden = true), NOTICE_MS);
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
    if (offline) { offline = false; say(""); }
  } catch (e) {
    if (!offline) say(e.message);
    offline = true;
  }
}

// --- where you are ---

const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const toPosition = ({ coords: c }) => ({ lat: c.latitude, lon: c.longitude, accuracy: c.accuracy });
function findMe() {
  return new Promise((done) => {
    if (!navigator.geolocation) return done(null);
    navigator.geolocation.getCurrentPosition((p) => {
      state.position = toPosition(p);
      api.here(state.position.lat, state.position.lon).then(reload).catch((e) => say(e.message));
      refresh();
      done(state.position);
    }, () => done(null), { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
  });
}
function watchPosition(onMove) {
  if (!navigator.geolocation) return () => {};
  const id = navigator.geolocation.watchPosition((p) => onMove((state.position = toPosition(p))), () => {}, { enableHighAccuracy: true, maximumAge: 1000 });
  return () => navigator.geolocation.clearWatch(id);
}
async function centreOnMe() {
  const me = await Promise.race([findMe(), wait(LOCATION_WAIT_MS)]); // the browser's question may go unanswered
  if (me) return map.fly(me, 14);
  const base = basePlace();
  if (base) map.fly(base, 13);
  say(base ? `Your location is off, so this is ${base.role === "here" ? "where you last were" : base.name}.` : "Your location is off. Allow it for this page, or search for a place.");
}
/** Where things start from: the device, else home, else work, else the first saved place. */
const basePlace = () => state.position ?? state.server.places[0];

const app = {
  api, state, go, back, home, refresh, reload, act, say, fill, announce, watchPosition, revealRoad,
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

/** The map edges hidden behind panels, measured from the part left free. */
function padding() {
  const all = slot.map.getBoundingClientRect(), free = slot.free.getBoundingClientRect();
  return { left: free.left - all.left, right: all.right - free.right, top: free.top - all.top, bottom: all.bottom - free.bottom };
}

async function start() {
  fill(slot.tools, iconButton("bell", "Alerts", () => trail.at(-1).name !== "alerts" && go("alerts")), iconButton("locate", "Go to your location", centreOnMe));
  let config;
  [config] = await Promise.all([api.config(), reload()]);
  map = await createMap(slot.map, config, {
    padding,
    onMove: (center) => view?.onMove?.(center),
    onTap: (point) => (view?.onTap ? view.onTap(point) : ["home", "place"].includes(trail.at(-1).name) && go("find", { use: "open", point })),
  });
  badges = createBadges(map);
  trail = [{ name: "home", params: {} }];
  const last = JSON.parse(localStorage.getItem(LAST_VIEW) ?? "null");
  if (last && VIEWS[last.name]) trail.push(last);
  const base = basePlace();
  if (base) map.jump(base, 12); // before the view opens, which may then move somewhere closer
  open();
  findMe().then((me) => me && trail.length === 1 && view?.map?.().places && map.fly(me, 12));
  api.live(poll);
  setInterval(poll, POLL_MS);
  setInterval(refresh, POLL_MS / 2); // keeps "in 35 min" honest
  addEventListener("resize", () => map.resize());
}

start().catch((e) => say(e.message));
