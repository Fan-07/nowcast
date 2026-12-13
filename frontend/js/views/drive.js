// Turn-by-turn for the movement plan. Follows the device when it is on the way; otherwise
// previews each step. Ends when the plan does.
import { h } from "../dom.js";
import { CONDITIONS, clock, distance, duration, nowSeconds, rank } from "../format.js";
import { icon } from "../icons.js";
import { arrow, atMetres, hazards, locate, nextStep, stopsAhead, weatherAhead } from "../nav.js";
import { iconButton } from "../components/parts.js";

const REFRESH_MS = 5 * 60000;
const ON_ROAD_METRES = 500, OFF_ROAD_METRES = 50, OFF_ROAD_FIXES = 3, ARRIVED_METRES = 30;

export function driveView(app, params) {
  let stops = params.stops, mode = params.mode ?? app.state.server.plan?.mode ?? "drive", route = null, place = null, preview = true, strays = 0, loading = false, watch, timer, lock, warned = 0, failed = null;
  const el = h("div");

  async function load(from) {
    if (loading) return;
    loading = true;
    try {
      if (from) {
        stops = params.stops = [{ name: "Your location", ...from }, ...stopsAhead(route, place, stops)];
        if (app.state.server.plan) app.api.changePlan(stops).then(app.reload, () => {}); // what is left of the plan
      }
      route = await app.api.route(stops, undefined, mode);
      failed = null;
      place = app.state.position && !preview ? locate(route, [app.state.position.lat, app.state.position.lon]) : atMetres(route, 0);
      strays = 0;
      app.revealRoad(false);
      warn();
    } catch (e) {
      if (route) app.say(e.message); else failed = e.message;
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
    if (!route || loading) return;
    const here = locate(route, [position.lat, position.lon], preview ? null : place);
    if (preview && here.offset > ON_ROAD_METRES) return;
    preview = false;
    place = here;
    strays = here.offset > Math.max(OFF_ROAD_METRES, 1.5 * position.accuracy) ? strays + 1 : 0;
    if (strays >= OFF_ROAD_FIXES) load({ lat: position.lat, lon: position.lon }); else show();
  }
  const show = () => { app.map.follow(place, place.heading); app.refresh(); };
  const step = (by) => {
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
      navigator.wakeLock?.request("screen").then((l) => (lock = l), () => {});
      await load();
      if (route && app.state.position) moved(app.state.position);
    },
    leave() { watch?.(); clearInterval(timer); lock?.release(); app.map.release(); },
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
          weather && h("p", { class: "headline-line", "data-condition": weather.condition }, icon(weather.condition), weather.clears ? `${CONDITIONS[weather.condition]} clears in ${duration(weather.seconds)}` : `${CONDITIONS[weather.condition]} in ${duration(weather.seconds)}`),
          h("div", { class: "drive__summary" },
            h("div", null, h("p", { class: "drive__arrive" }, clock(nowSeconds() + seconds, route.timezone)), h("p", { class: "quiet" }, arrived ? "Arrived" : `${duration(seconds)}, ${distance(left)}`)),
            iconButton("weather", "Weather, keeping the plan", app.toWeather, { "data-focus": "weather" }),
            preview && h("div", { class: "drive__preview" }, iconButton("back", "Previous step", () => step(-1), { "data-focus": "prev" }), iconButton("back", "Next step", () => step(1), { "data-focus": "next", "data-flip": "true" })),
            endButton(end)),
          preview && h("p", { class: "quiet" }, "Preview. Live directions begin when you're near the start.")));
    },
  };
}

const endButton = (end) => h("button", { class: "button button--end", type: "button", "data-focus": "end-plan", onclick: end }, "End Movement Plan");
