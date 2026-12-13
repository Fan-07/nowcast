// Choosing a place by name and by map at once: typing moves the map, moving the map renames.
import { h } from "../dom.js";
import { icon } from "../icons.js";
import { iconButton, row } from "../components/parts.js";
import { placeGlyph } from "./explore.js";

const TYPING_MS = 250, MOVING_MS = 350;

/** params.use: "open" (show its weather) or a function taking the chosen { name, lat, lon }. */
export function findView(app, { use, point, title = "Use this place" }) {
  const session = crypto.randomUUID();
  let chosen = null, asked = 0, timer;

  const input = h("input", { class: "search__input", type: "search", placeholder: "Search, or move the map", "aria-label": "Place name", autocomplete: "off", enterkeyhint: "search" });
  const results = h("div", { class: "list", role: "listbox", "aria-label": "Suggestions" });
  const confirm = h("button", { class: "button button--primary button--wide", type: "button", disabled: true, onclick: () => accept() }, use === "open" ? "See the weather here" : title);

  const choose = (place) => { chosen = place; confirm.disabled = !place; };
  const accept = () => (use === "open" ? app.go("place", { place: chosen }, true) : use(chosen));

  /** Runs `work` after a pause, and drops its answer if something newer has started. */
  const latest = (wait, work) => {
    clearTimeout(timer);
    const mine = ++asked;
    timer = setTimeout(async () => {
      try { await work(() => mine === asked); } catch (e) { if (mine === asked) app.say(e.message); }
    }, wait);
  };

  const suggestions = () => {
    const saved = app.state.server.places;
    results.replaceChildren(...saved.map((p) => row({ key: `f${p.id}`, glyph: placeGlyph(p), title: p.name, onclick: () => settle(p) })));
  };
  /** A place picked by name: show it under the pin, ready to confirm or nudge. */
  function settle(place) {
    asked++;
    choose({ name: place.name, lat: place.lat, lon: place.lon });
    input.value = place.name;
    results.replaceChildren();
    app.map.fly(place, 15);
    confirm.focus();
  }
  function moved({ lat, lon }) {
    choose({ name: "Pinned place", lat, lon });
    results.replaceChildren();
    latest(MOVING_MS, async (current) => {
      const found = await app.api.reverse({ lat, lon });
      if (!current()) return;
      choose({ name: found.name, lat, lon });
      input.value = found.name;
    });
  }

  input.addEventListener("input", () => {
    const q = input.value.trim();
    choose(null);
    if (q.length < 2) { asked++; return suggestions(); }
    latest(TYPING_MS, async (current) => {
      const found = await app.api.search(q, app.map.center(), session);
      if (!current()) return;
      results.replaceChildren(...found.map((f, i) => row({ key: `r${i}`, glyph: "pin", title: f.name, detail: f.detail, onclick: async () => {
        try { settle(f.ref ? { name: f.name, ...(await app.api.resolve(f.ref, session)) } : f); } catch (e) { app.say(e.message); }
      } })));
      if (!found.length) results.replaceChildren(h("p", { class: "quiet" }, "Nothing by that name. Move the map to pin it instead."));
    });
  });
  input.addEventListener("keydown", (e) => e.key === "Enter" && (chosen ? accept() : results.querySelector("button")?.click()));

  return {
    el: h("div", { class: "panel" }, h("div", { class: "search" }, iconButton("back", "Back", app.back), input, icon("search")), results, confirm),
    map: () => ({ pin: true }),
    start() {
      if (point) { app.map.fly(point); moved(point); } else { suggestions(); input.focus(); }
    },
    onMove: moved,
    onTap(at) { app.map.fly(at); moved(at); },
    leave: () => { asked++; clearTimeout(timer); },
    update() {},
  };
}
