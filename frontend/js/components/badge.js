import { conditionName, degrees, distance, duration } from "../format.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";

/** A temperature and condition label on the map. `kind`: place, stop, shift (weather turns here). */
function badge({ kind, name, condition, temperature, isDay, onclick }) {
  const words = condition && `${conditionName(condition, isDay)}, ${degrees(temperature)}`;
  const inside = [condition && h("span", { class: "badge__weather" }, icon(condition, { isDay }), degrees(temperature)), name && h("span", { class: "badge__name" }, name)];
  return h(onclick ? "button" : "div", { class: "badge", "data-kind": kind, "data-condition": condition, "aria-label": [name, words].filter(Boolean).join(": "), onclick: onclick && ((e) => { e.stopPropagation(); onclick(); }) }, inside);
}

/** Traffic on the route. Tapping it opens a short note; tapping again closes it. */
function hazard({ speed, road, metres, delay }) {
  const title = speed === "jam" ? "Traffic jam" : "Slow traffic";
  const where = `${distance(metres)} ${road ? `on ${road}` : "of the route"}`;
  const el = h("button", { class: "hazard", type: "button", "data-speed": speed, "aria-expanded": "false", "aria-label": `${title}: ${where}`, onclick: (e) => {
    e.stopPropagation();
    el.setAttribute("aria-expanded", String(el.getAttribute("aria-expanded") !== "true"));
  } }, icon("hazard"),
  h("span", { class: "hazard__note" }, h("strong", null, title), h("span", null, where), delay >= 60 && h("span", null, `Traffic adds ${duration(delay)} to the trip`)));
  return el;
}

export const dot = () => h("div", { class: "me", "aria-label": "Your location" });

/** Remembers each label, so one that looks the same is moved rather than rebuilt. */
export function createBadges(map) {
  let made = new Map();
  return (list) => {
    const next = new Map();
    for (const b of list) {
      const { key, lat, lon, onclick, ...look } = b;
      const looks = JSON.stringify(look), old = made.get(key);
      next.set(key, old?.looks === looks ? old : { looks, el: b.kind === "me" ? dot() : b.kind === "hazard" ? hazard(look) : badge({ ...look, onclick }) });
    }
    made = next;
    map.badges(list.map((b) => ({ key: b.key, lat: b.lat, lon: b.lon, el: made.get(b.key).el })));
  };
}
