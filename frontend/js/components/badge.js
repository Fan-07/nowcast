import { conditionName, degrees, distance, duration } from "../format.js";
import { h, s } from "../dom.js";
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

/** Where you are. Tapping it brings the map back to you. */
export const dot = (onclick) => onclick
  ? h("button", { class: "me", type: "button", "aria-label": "Your location: show it on the map", onclick: (e) => { e.stopPropagation(); onclick(); } })
  : h("div", { class: "me", "aria-label": "Your location" });

const DRAG_PX = 8; // a press that moves less than this is a tap
const stopOf = new WeakMap(); // label → the place a dragged line can start or end at

/** Drag from this label to another one to ask for the route between them. */
function linkable(el, onLink) {
  el.dataset.link = "";
  const still = (e) => e.stopPropagation(); // keeps the map from panning under the drag
  el.addEventListener("mousedown", still);
  el.addEventListener("touchstart", still, { passive: true });
  el.addEventListener("pointerdown", (down) => {
    if (down.button > 0) return;
    down.stopPropagation();
    const box = el.querySelector(".badge__weather, .badge__name") ?? el, r = box.getBoundingClientRect();
    const from = { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    let line = null, target = null;
    const move = (e) => {
      if (!line && Math.hypot(e.clientX - down.clientX, e.clientY - down.clientY) < DRAG_PX) return;
      if (!line) {
        line = s("svg", { class: "link-line", "aria-hidden": "true" }, s("line", { x1: from.x, y1: from.y, x2: from.x, y2: from.y }), s("circle", { r: 6, cx: from.x, cy: from.y }));
        document.body.append(line);
        el.dataset.dragging = "";
      }
      line.firstChild.setAttribute("x2", e.clientX);
      line.firstChild.setAttribute("y2", e.clientY);
      line.lastChild.setAttribute("cx", e.clientX);
      line.lastChild.setAttribute("cy", e.clientY);
      const over = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-link]");
      const next = over && over !== el ? over : null;
      if (next !== target) { target?.removeAttribute("data-target"); next?.setAttribute("data-target", ""); target = next; }
    };
    const end = (e) => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", end);
      removeEventListener("pointercancel", end);
      if (!line) return;
      line.remove();
      el.removeAttribute("data-dragging");
      target?.removeAttribute("data-target");
      // the press ended somewhere else, so the browser may report a click there: not a tap
      const swallow = (c) => { c.stopPropagation(); c.preventDefault(); };
      addEventListener("click", swallow, { capture: true, once: true });
      setTimeout(() => removeEventListener("click", swallow, { capture: true }), 0);
      if (target && e.type === "pointerup") onLink(stopOf.get(el), stopOf.get(target));
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", end);
    addEventListener("pointercancel", end);
  });
}

/** Remembers each label, so one that looks the same is moved rather than rebuilt.
 * onLink(from, to) runs when one label is dragged onto another. */
export function createBadges(map, { onLink } = {}) {
  let made = new Map();
  return (list) => {
    const next = new Map();
    for (const b of list) {
      const { key, lat, lon, onclick, link, ...look } = b;
      const looks = JSON.stringify([look, !!link]), old = made.get(key);
      if (old?.looks === looks) { if (link) stopOf.set(old.el, link); next.set(key, old); continue; }
      const el = b.kind === "me" ? dot(onclick) : b.kind === "cursor" ? h("div", { class: "me me--cursor", "aria-hidden": "true" }) : b.kind === "hazard" ? hazard(look) : badge({ ...look, onclick });
      if (link) stopOf.set(el, link);
      if (link && onLink) linkable(el, onLink);
      next.set(key, { looks, el });
    }
    made = next;
    map.badges(list.map((b) => ({ key: b.key, lat: b.lat, lon: b.lon, el: made.get(b.key).el })));
  };
}
