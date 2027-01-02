// Turn-by-turn for the movement plan. Follows the device when it is on the way; otherwise
// previews each step. Ends when the plan does.
import { h } from "../dom.js";
import { CONDITIONS, clock, distance, duration, nowSeconds, rank } from "../format.js";
import { icon } from "../icons.js";
import { arrow, atMetres, hazards, locate, nextStep, stopsAhead, weatherAhead } from "../nav.js";
import { button, iconButton } from "../components/parts.js";

const REFRESH_MS = 5 * 60000;
const ON_ROAD_METRES = 500, OFF_ROAD_METRES = 50, OFF_ROAD_FIXES = 3, ARRIVED_METRES = 30;
const RETRY_OFFLINE_MS = 60000; // with no signal, ask for a new route at most this often

export function driveView(app, params) {
  let cheering = false, cheered = false; // the arrival message: showing now, and shown already
  let held = false; // stepping through holds the map still; "Follow me" lets it go
  let stops = params.stops, mode = params.mode ?? app.state.server.plan?.mode ?? "drive", route = null, place = null, preview = true, strays = 0, loading = false, watch, timer, lock, tracking = false, warned = 0, failed = null;
  let offline = null; // when the signal went: the trip goes on with the saved road and forecast
  const el = h("div");

  async function load(from) {
    if (loading) return;
    loading = true;
    try {
      if (from) {
        stops = params.stops = [{ name: "Your location", ...from }, ...stopsAhead(route, place, stops)];
        if (app.state.server.plan) app.api.changePlan(stops).then(app.reload, () => {}); // what is left of the plan
      }
      const found = await app.api.tripRoute(stops, mode);
      if (found.offline && route) throw Object.assign(new Error("offline"), { offline: true }); // keep the road we're on
      route = found;
      route.saved_at ??= Date.now() / 1000;
      offline = route.offline ? Date.now() : null;
      if (!offline) app.api.keepMap(route.points); // the map along it, for when the signal goes
      failed = null;
      place = app.state.position && !preview ? locate(route, [app.state.position.lat, app.state.position.lon]) : atMetres(route, 0);
      strays = 0;
      app.revealRoad(false);
      warn();
    } catch (e) {
      if (route && e.offline) offline = Date.now(); // carry on with the road we have
      else if (route) app.say(e.message); else failed = e.message;
    } finally {
      loading = false;
      if (route) show(); else app.refresh();
    }
  }

  /** Speak up only when the road ahead gets worse than what was last announced. */
  function warn() {
    const headline = route.departures[0]?.headline;
    const worst = headline ? rank(headline.kind) : 0;
    if (worst > warned) app.announce([{ id: "drive", created_at: nowSeconds(), subject: "route", label: stops.at(-1).name, headline }]);
    warned = worst;
  }

  function moved(position) {
    if (!route || loading || held) return;
    const here = locate(route, [position.lat, position.lon], preview ? null : place);
    if (preview && here.offset > ON_ROAD_METRES) return;
    preview = false;
    place = here;
    strays = here.offset > Math.max(OFF_ROAD_METRES, 1.5 * position.accuracy) ? strays + 1 : 0;
    if (strays >= OFF_ROAD_FIXES && !(offline && Date.now() - offline < RETRY_OFFLINE_MS)) return load({ lat: position.lat, lon: position.lon });
    if (!cheered && (route.metres.at(-1) - place.metres < ARRIVED_METRES || !nextStep(route, place))) {
      cheered = cheering = true; // only a real arrival, never one reached by stepping through
      navigator.vibrate?.([80, 60, 80]);
    }
    show();
  }
  /** Back to following the device after stepping through. */
  const follow = () => { held = preview = false; place = null; moved(app.state.position); };
  function show() {
    if (preview) {
      tracking = false;
      app.live.preview();
      app.map.follow(place, place.heading);
      return app.refresh();
    }
    app.live.drive(route, place);
    if (!tracking) tracking = app.live.track("drive");
    app.redraw(); // about once a second, so not under a finger
  }
  const awake = () => !document.hidden && navigator.wakeLock?.request("screen").then((l) => (lock = l), () => {});
  const step = (by) => {
    preview = held = true; // stepping takes over from following until "Follow me"
    const next = nextStep(route, place), current = next ? next.position : route.steps.length;
    const wanted = Math.max(1, Math.min(route.steps.length, current + by)); // stand at the step before it
    place = atMetres(route, route.metres[route.steps[wanted - 1].index]);
    show();
  };
  const end = () => (app.state.server.plan ? app.endPlan() : (app.home(), app.overview()));

  return {
    el,
    full: true,
    map: () => ({ route, departure: route?.departures[0], stops, driver: place, hazards: route && hazards(route) }),
    async start() {
      watch = app.watchPosition(moved);
      timer = setInterval(() => route && load(preview ? undefined : { lat: place.lat, lon: place.lon }), REFRESH_MS);
      awake();
      document.addEventListener("visibilitychange", awake); // the phone lets go of it when the app is left
      await load();
      if (route && app.state.position) moved(app.state.position);
    },
    leave() { watch?.(); clearInterval(timer); document.removeEventListener("visibilitychange", awake); lock?.release(); app.live.free(); app.map.release(); },
    update({ server }) {
      if (!server.plan && params.planned) return app.home(); // ended somewhere else
      params.planned = !!server.plan;
      if (!route) return app.fill(el, h("div", { class: "drive__foot" }, h("p", null, failed ?? "Finding the way…"), endButton(end)));
      const next = nextStep(route, place), left = route.metres.at(-1) - place.metres, seconds = route.seconds.at(-1) - place.seconds;
      const arrived = left < ARRIVED_METRES || !next;
      const weather = route.departures[0] && weatherAhead(route, route.departures[0], place);
      app.fill(el,
        h("div", { class: "drive__next", role: "status" }, icon(arrived ? "pin" : arrow(next.maneuver)),
          h("div", null, !arrived && h("p", { class: "drive__away" }, distance(next.away)), h("p", { class: "drive__instruction" }, arrived ? `You're at ${stops.at(-1).name}` : next.instruction))),
        h("div", { class: "drive__foot" },
          offline && h("p", { class: "quiet" }, `No signal. Following the saved road, with the forecast from ${clock(route.saved_at, route.timezone)}.`),
          weather && h("p", { class: "headline-line", "data-condition": weather.condition }, icon(weather.condition), weather.clears ? `${CONDITIONS[weather.condition]} clears in ${duration(weather.seconds)}` : `${CONDITIONS[weather.condition]} in ${duration(weather.seconds)}`),
          h("div", { class: "drive__summary" },
            h("div", null, h("p", { class: "drive__arrive" }, clock(nowSeconds() + seconds, route.timezone)), h("p", { class: "quiet" }, arrived ? "Arrived" : `${duration(seconds)}, ${distance(left)}`)),
            iconButton("weather", "Weather, keeping the plan", app.toWeather, { "data-focus": "weather" }),
            h("div", { class: "drive__preview", role: "group", "aria-label": "Move along the route" }, iconButton("back", "Previous direction", () => step(-1), { "data-focus": "prev" }), iconButton("back", "Next direction", () => step(1), { "data-focus": "next", "data-flip": "true" })),
            endButton(end)),
          !preview && app.live.mode !== "drive" && h("div", { class: "actions" }, button("Back to me", () => app.live.track("drive"), true)),
          preview && (app.state.position && route && locate(route, [app.state.position.lat, app.state.position.lon]).offset < ON_ROAD_METRES
            ? h("div", { class: "actions" }, button("Follow me", follow, true))
            : h("p", { class: "quiet" }, "Preview. Live directions begin when you're near the start."))),
        cheering && h("div", { class: "arrival", role: "alertdialog", "aria-labelledby": "arrival-title" },
          h("p", { class: "arrival__title", id: "arrival-title" }, "You made it!"),
          h("p", { class: "arrival__text" }, `Congratulations on reaching ${stops.at(-1).name}.`),
          h("div", { class: "actions" }, endButton(end), button("Close", () => { cheering = false; app.refresh(); }))));
    },
  };
}

const endButton = (end) => h("button", { class: "button button--end", type: "button", "data-focus": "end-plan", onclick: end }, "End Movement Plan");
