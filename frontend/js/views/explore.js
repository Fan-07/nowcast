import { h } from "../dom.js";
import { MODES, clockText, dayList, degrees, when } from "../format.js";
import { icon } from "../icons.js";
import { miniBadge, row } from "../components/parts.js";
import { planCard } from "../components/plan.js";

const GLYPH = { here: "locate", home: "home", work: "work" };
export const placeGlyph = (place) => GLYPH[place.role] ?? "star";
export const weatherSide = (hour) => hour && [icon(hour.condition, { isDay: hour.is_day }), degrees(hour.temperature)];

/** A saved place's row: its weather now, and an X to forget it (not for where you are). */
export const placeRow = (app, p, onclick) => row({
  key: `p${p.id}`, glyph: placeGlyph(p), title: app.nameOf(p), side: miniBadge(p.hours[0]), onclick,
  onRemove: p.role !== "here" && (() => app.act(async () => { await app.api.removePlace(p.id); await app.reload(); app.say(`${p.name} removed.`); })),
});

/** A saved trip's row: when it leaves, the weather where it ends, and an X to delete it. */
export const tripRow = (app, t) => row({
  key: `t${t.id}`, glyph: t.mode ?? "road", title: t.name,
  detail: `${MODES[t.mode] ?? MODES.drive} · ${dayList(t.days)}, leaving ${clockText(t.depart)} · next ${when(t.next_departure, t.timezone)}`,
  side: miniBadge(t.at_stops?.at(-1)), onclick: () => app.go("route", { trip: t.id }),
  onRemove: () => app.act(async () => { await app.api.removeTrip(t.id); await app.reload(); app.say(`${t.name} deleted.`); }),
});

/** Search, the plan being followed, saved places and regular trips. */
export function exploreView(app) {
  const el = h("div", { class: "panel" });
  return {
    el,
    map: () => ({ places: true }),
    update({ server }) {
      const { places, trips, plan } = server;
      app.fill(el,
        h("button", { class: "search-button", type: "button", "data-focus": "search", onclick: () => app.go("find", { use: "open" }) }, icon("search"), "Where to?"),
        plan && planCard(app, plan),
        places.length > 0 && h("div", { class: "list" }, places.map((p) => placeRow(app, p, () => app.go("place", { id: p.id })))),
        trips.length > 0 && h("div", { class: "list" }, trips.map((t) => tripRow(app, t))),
        places.filter((p) => p.role !== "here").length + (places.some((p) => p.role === "here") || app.state.position ? 1 : 0) >= 2 &&
          h("p", { class: "caption" }, "Drag from one place to another on the map for the route between them."),
        !places.length && h("p", { class: "quiet" }, "Search for a place, tap the map, or press the location button to see what's coming."));
    },
  };
}
