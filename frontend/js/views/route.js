import { h } from "../dom.js";
import { CONDITIONS, MODES, clock, distance, duration, hourName, rank, when, conditionName } from "../format.js";
import { icon } from "../icons.js";
import { arrow, atMetres, hazards, stopWeather } from "../nav.js";
import { button, days, field, formPanel, headlineLine, iconButton, panelHead, stopRow } from "../components/parts.js";
import { createTimeline, level } from "../components/timeline.js";

const MAX_STOPS = 7;

/** Car, Cycle and Walk side by side: how long, how far, and the weather on the way. */
function modeBar(modes, chosen, pick) {
  return h("div", { class: "modes", role: "radiogroup", "aria-label": "How you travel" }, Object.entries(MODES).map(([mode, label]) => {
    const found = modes?.find((m) => m.mode === mode), missing = !!found?.error;
    return h("button", { class: "mode", type: "button", role: "radio", "aria-checked": String(mode === chosen), "data-focus": `mode-${mode}`, disabled: missing && mode !== chosen, onclick: () => pick(mode) },
      h("span", { class: "mode__name" }, icon(mode), label),
      h("span", { class: "mode__eta" }, !found ? "…" : missing ? "No route" : duration(found.seconds)),
      found && !missing && h("span", { class: "mode__detail" }, distance(found.metres)),
      found?.condition && h("span", { class: "mode__weather", "data-condition": found.condition }, icon(found.condition), CONDITIONS[found.condition]));
  }));
}

/** params: { stops, mode } for a new route, { trip } for a saved one. */
export function routeView(app, params) {
  const trip = params.trip && app.state.server.trips.find((t) => t.id === params.trip);
  let stops = params.stops ?? trip?.stops, mode = params.mode ?? trip?.mode ?? "drive", route = null, failed = null, at = 0, asked = 0, modes = null, modesFor = "";
  let stepAt = null, cursor = null; // the direction the map is showing; null: the whole route
  params.stops = stops;
  const timeline = createTimeline({ label: "Departure time", onPick: (i) => { at = i; app.refresh(); } });
  const top = h("div", { class: "stack" }), bottom = h("div", { class: "stack" });
  const el = h("div", { class: "panel" }, top, timeline.el, bottom);

  async function load() {
    const mine = ++asked, leaving = route?.departures[at]?.at ?? trip?.next_departure;
    failed = null;
    app.refresh();
    const key = JSON.stringify(stops);
    if (key !== modesFor) {
      modesFor = key;
      modes = null;
      app.api.modes(stops).then((found) => { if (modesFor === key) { modes = found; app.refresh(); } }, () => {});
    }
    try {
      const found = await app.api.route(stops, trip && !route ? trip.next_departure : undefined, mode);
      if (mine !== asked) return;
      route = found;
      stepAt = cursor = null;
      at = leaving ? Math.max(0, route.departures.findIndex((d) => d.at >= leaving - 60)) : 0;
      app.map.fit(route.points);
      app.revealRoad();
    } catch (e) {
      if (mine !== asked) return;
      route = null;
      failed = e.message;
    }
    app.refresh();
  }
  const change = (next) => { stops = params.stops = next; load(); };
  const turns = () => route.steps.filter((s) => s.instruction);
  /** Move the map to one direction of the route, or back to the whole of it. */
  const stepTo = (i) => {
    const list = turns();
    stepAt = Math.max(0, Math.min(list.length - 1, i));
    cursor = atMetres(route, route.metres[list[stepAt].index]);
    app.map.follow(cursor, cursor.heading);
    app.refresh();
  };
  const whole = () => { stepAt = cursor = null; app.map.release(); app.map.fit(route.points); app.refresh(); };
  const stepper = () => {
    const list = turns(), step = list[stepAt];
    return h("div", { class: "stepper", role: "group", "aria-label": "Move along the route" },
      iconButton("back", "Previous direction", () => stepTo(stepAt == null ? 0 : stepAt - 1), { "data-focus": "step-back", disabled: stepAt === 0 }),
      h("div", { class: "stepper__text", "aria-live": "polite" },
        h("strong", null, step ? `${stepAt + 1} of ${list.length}` : "Move along the route"),
        h("span", null, step ? step.instruction : `${list.length} directions, one at a time`)),
      iconButton("back", "Next direction", () => stepTo(stepAt == null ? 0 : stepAt + 1), { "data-focus": "step-next", "data-flip": "true", disabled: stepAt === list.length - 1 }),
      step && iconButton("close", "Show the whole route", whole, { "data-focus": "step-whole" }));
  };
  const pickMode = (next) => { if (next === mode) return; mode = params.mode = next; route = null; load(); };
  const start = () => app.act(async () => {
    await app.api.startPlan({ name: (trip?.name ?? `To ${stops.at(-1).name}`).slice(0, 80), stops, mode });
    app.allowNotifications();
    await app.reload();
    app.go("drive", { stops, mode });
  });
  const pickStop = (i) => app.go("find", { point: stops[i], title: "Use this place", use: (p) => { const next = [...stops]; next[i] = p; app.go("route", { stops: next, trip: params.trip }, true); } });

  return {
    el,
    map: () => ({ route, departure: route?.departures[at], stops, cursor, hazards: route && hazards(route), ghosts: modes?.filter((m) => m.mode !== mode && m.points).map((m) => m.points) }),
    start: load,
    leave: () => { asked++; if (cursor) app.map.release(); },
    update() {
      if (!stops) return app.home();
      const leaving = route?.departures[at], weather = route ? stopWeather(route, leaving) : [];
      timeline.el.hidden = !leaving;
      app.fill(top,
        panelHead(trip?.name ?? "Directions", app.back,
          iconButton("swap", "Reverse the route", () => change([...stops].reverse())),
          stops.length < MAX_STOPS && iconButton("plus", "Add a stop", () => app.go("find", { title: "Add this stop", use: (p) => app.go("route", { stops: [...stops.slice(0, -1), p, stops.at(-1)], trip: params.trip }, true) }))),
        modeBar(modes, mode, pickMode),
        h("ol", { class: "stops" }, stops.map((s, i) => stopRow({
          key: `s${i}`, name: s.name, weather: weather[i], onclick: () => pickStop(i),
          time: weather[i] && `${i ? "Arrive" : "Leave"} ${clock(weather[i].at, route.timezone)}`,
          onRemove: stops.length > 2 && (() => change(stops.filter((_, k) => k !== i))),
        }))),
        !route && h("p", { class: "quiet" }, failed ?? "Finding the way…"),
        route && !leaving && h("p", { class: "quiet" }, "There is no forecast for this route right now. Directions still work."),
        route && h("p", { class: "trip-size" }, h("strong", null, duration(route.seconds.at(-1))), distance(route.metres.at(-1))),
        route?.delay >= 60 && h("p", { class: "traffic-line" }, icon("hazard"), `Traffic adds ${duration(route.delay)}`),
        route?.warnings.map((w) => h("p", { class: "caption" }, w)),
        route?.steps.some((s) => s.instruction) && stepper(),
        leaving && (headlineLine(leaving.headline, "route") ?? h("p", { class: "headline-line" }, icon(leaving.condition), "No bad weather on the way")),
        leaving && h("p", { class: "caption" }, h("span", null, `Leave ${leaveTime(route, at)}`), h("span", null, `Arrive ${clock(leaving.arrive, route.timezone)}`)));
      if (leaving) timeline.update(route.departures.map((d, i) => ({
        level: level(d.chance, rank(d.condition)), condition: d.condition,
        tick: i === 0 ? leaveTime(route, 0).replace("now", "Now") : i % 6 === 0 && i < route.departures.length - 2 ? hourName(d.at, route.timezone) : null,
        text: `Leave ${clock(d.at, route.timezone)}, arrive ${clock(d.arrive, route.timezone)}: ${conditionName(d.condition)}, ${d.chance}% chance of rain`,
      })), at);
      app.fill(bottom, route && [
        h("div", { class: "actions" }, button("Start", start, true), button(trip ? "Edit trip" : "Save trip", () => app.go("trip", { stops, mode, trip: params.trip }))),
        h("details", { class: "more", "data-focus": "steps" }, h("summary", null, "Steps"), h("ol", { class: "steps" }, route.steps.filter((s) => s.instruction).map((s) =>
          h("li", { class: "steps__step" }, icon(arrow(s.maneuver)), h("span", null, s.instruction), s.metres > 0 && h("span", { class: "steps__away" }, distance(s.metres)))))),
      ]);
    },
  };
}
const leaveTime = (route, i) => { const t = route.departures[i].at; return Math.abs(t - Date.now() / 1000) < 300 ? "now" : when(t, route.timezone); };

export function tripView(app, { stops, mode, trip: id }) {
  const trip = id && app.state.server.trips.find((t) => t.id === id);
  return {
    map: () => ({ keep: true }),
    update() {},
    ...formPanel({
      title: trip ? "Edit trip" : "Save trip", action: "Save trip", onBack: app.back,
      fields: [
        field("Name", h("input", { class: "input", name: "name", value: trip?.name ?? `To ${stops.at(-1).name}`.slice(0, 80), required: true, maxlength: 80, pattern: ".*\\S.*" })),
        field("Leaving at", h("input", { class: "input", type: "time", name: "depart", value: trip?.depart ?? "08:30", required: true })),
        days(trip?.days ?? "01234"),
        h("p", { class: "quiet" }, "You'll hear about bad weather on this road up to 4 hours before you leave."),
      ],
      onSave: (form) => app.act(async () => {
        app.allowNotifications();
        const saved = await app.api.saveTrip(id, { ...form, stops, mode });
        await app.reload();
        app.home();
        app.go("route", { trip: saved.id });
      }),
      danger: trip && button("Remove trip", () => app.act(async () => { await app.api.removeTrip(id); await app.reload(); app.home(); })),
    }),
  };
}
