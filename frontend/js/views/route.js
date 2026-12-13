import { h } from "../dom.js";
import { clock, distance, duration, hourName, rank, when, conditionName } from "../format.js";
import { icon } from "../icons.js";
import { arrow } from "../nav.js";
import { button, days, field, formPanel, headlineLine, iconButton, panelHead } from "../components/parts.js";
import { createTimeline, level } from "../components/timeline.js";

const MAX_STOPS = 7;

/** params: { stops } for a new route, { trip } for a saved one. */
export function routeView(app, params) {
  const trip = params.trip && app.state.server.trips.find((t) => t.id === params.trip);
  let stops = params.stops ?? trip?.stops, route = null, failed = null, at = 0, asked = 0;
  params.stops = stops;
  const timeline = createTimeline({ label: "Departure time", onPick: (i) => { at = i; app.refresh(); } });
  const top = h("div", { class: "stack" }), bottom = h("div", { class: "stack" });
  const el = h("div", { class: "panel" }, top, timeline.el, bottom);

  async function load() {
    const mine = ++asked, leaving = route?.departures[at]?.at ?? trip?.next_departure;
    failed = null;
    app.refresh();
    try {
      const found = await app.api.route(stops, trip && !route ? trip.next_departure : undefined);
      if (mine !== asked) return;
      route = found;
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
  const pickStop = (i) => app.go("find", { point: stops[i], title: "Use this place", use: (p) => { const next = [...stops]; next[i] = p; app.go("route", { stops: next, trip: params.trip }, true); } });

  return {
    el,
    map: () => ({ route, departure: route?.departures[at], stops }),
    start: load,
    leave: () => { asked++; },
    update() {
      if (!stops) return app.home();
      const leaving = route?.departures[at];
      timeline.el.hidden = !leaving;
      app.fill(top,
        panelHead(trip?.name ?? "Directions", app.back,
          iconButton("swap", "Reverse the route", () => change([...stops].reverse())),
          stops.length < MAX_STOPS && iconButton("plus", "Add a stop", () => app.go("find", { title: "Add this stop", use: (p) => app.go("route", { stops: [...stops.slice(0, -1), p, stops.at(-1)], trip: params.trip }, true) }))),
        h("ol", { class: "stops" }, stops.map((s, i) => h("li", { class: "stops__stop" },
          h("button", { class: "stops__name", type: "button", "data-focus": `s${i}`, onclick: () => pickStop(i) }, s.name),
          i > 0 && i < stops.length - 1 && iconButton("close", `Remove ${s.name}`, () => change(stops.filter((_, k) => k !== i)))))),
        !route && h("p", { class: "quiet" }, failed ?? "Finding the road…"),
        route && !leaving && h("p", { class: "quiet" }, "There is no forecast for this route right now. Directions still work."),
        route && h("p", { class: "trip-size" }, h("strong", null, duration(route.seconds.at(-1))), distance(route.metres.at(-1))),
        leaving && (headlineLine(leaving.headline, "route") ?? h("p", { class: "headline-line" }, icon(leaving.condition), "No bad weather on the way")),
        leaving && h("p", { class: "caption" }, h("span", null, `Leave ${leaveTime(route, at)}`), h("span", null, `Arrive ${clock(leaving.arrive, route.timezone)}`)));
      if (leaving) timeline.update(route.departures.map((d, i) => ({
        level: level(d.chance, rank(d.condition)), condition: d.condition,
        tick: i === 0 ? leaveTime(route, 0).replace("now", "Now") : i % 6 === 0 && i < route.departures.length - 2 ? hourName(d.at, route.timezone) : null,
        text: `Leave ${clock(d.at, route.timezone)}, arrive ${clock(d.arrive, route.timezone)}: ${conditionName(d.condition)}, ${d.chance}% chance of rain`,
      })), at);
      app.fill(bottom, route && [
        h("div", { class: "actions" }, button("Start", () => app.go("drive", { stops }), true), button(trip ? "Edit trip" : "Save trip", () => app.go("trip", { stops, trip: params.trip }))),
        h("details", { class: "more", "data-focus": "steps" }, h("summary", null, "Steps"), h("ol", { class: "steps" }, route.steps.filter((s) => s.instruction).map((s) =>
          h("li", { class: "steps__step" }, icon(arrow(s.maneuver)), h("span", null, s.instruction), s.metres > 0 && h("span", { class: "steps__away" }, distance(s.metres)))))),
      ]);
    },
  };
}
const leaveTime = (route, i) => { const t = route.departures[i].at; return Math.abs(t - Date.now() / 1000) < 300 ? "now" : when(t, route.timezone); };

export function tripView(app, { stops, trip: id }) {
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
        const saved = await app.api.saveTrip(id, { ...form, stops });
        await app.reload();
        app.home();
        app.go("route", { trip: saved.id });
      }),
      danger: trip && button("Remove trip", () => app.act(async () => { await app.api.removeTrip(id); await app.reload(); app.home(); })),
    }),
  };
}
