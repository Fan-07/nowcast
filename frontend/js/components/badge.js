import { conditionName, degrees } from "../format.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";

/** A temperature and condition label on the map. `kind`: place, stop, shift (weather turns here). */
function badge({ kind, name, condition, temperature, isDay, onclick }) {
  const words = condition && `${conditionName(condition, isDay)}, ${degrees(temperature)}`;
  const inside = [condition && h("span", { class: "badge__weather" }, icon(condition, { isDay }), degrees(temperature)), name && h("span", { class: "badge__name" }, name)];
  return h(onclick ? "button" : "div", { class: "badge", "data-kind": kind, "data-condition": condition, "aria-label": [name, words].filter(Boolean).join(": "), onclick: onclick && ((e) => { e.stopPropagation(); onclick(); }) }, inside);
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
      next.set(key, old?.looks === looks ? old : { looks, el: b.kind === "me" ? dot() : badge({ ...look, onclick }) });
    }
    made = next;
    map.badges(list.map((b) => ({ key: b.key, lat: b.lat, lon: b.lon, el: made.get(b.key).el })));
  };
}
