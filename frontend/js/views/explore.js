import { h } from "../dom.js";
import { clockText, dayList, degrees, when } from "../format.js";
import { icon } from "../icons.js";
import { row } from "../components/parts.js";

const GLYPH = { here: "locate", home: "home", work: "work" };
export const placeGlyph = (place) => GLYPH[place.role] ?? "star";
export const weatherSide = (hour) => hour && [icon(hour.condition, { isDay: hour.is_day }), degrees(hour.temperature)];

/** Search, saved places and regular trips. */
export function exploreView(app) {
  const el = h("div", { class: "panel" });
  return {
    el,
    map: () => ({ places: true }),
    update({ server }) {
      const { places, trips } = server;
      app.fill(el,
        h("button", { class: "search-button", type: "button", "data-focus": "search", onclick: () => app.go("find", { use: "open" }) }, icon("search"), "Where to?"),
        places.length > 0 && h("div", { class: "list" }, places.map((p) =>
          row({ key: `p${p.id}`, glyph: placeGlyph(p), title: p.name, side: weatherSide(p.hours[0]), onclick: () => app.go("place", { id: p.id }) }))),
        trips.length > 0 && h("div", { class: "list" }, trips.map((t) =>
          row({ key: `t${t.id}`, glyph: "road", title: t.name, detail: `${dayList(t.days)}, leaving ${clockText(t.depart)}`, side: when(t.next_departure, t.timezone), onclick: () => app.go("route", { trip: t.id }) }))),
        !places.length && h("p", { class: "quiet" }, "Search for a place, tap the map, or allow your location to see what's coming."));
    },
  };
}
