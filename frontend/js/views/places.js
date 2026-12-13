// Saved places as large pills, and search to add or look at another.
import { h } from "../dom.js";
import { conditionName, degrees, headlineText, today } from "../format.js";
import { icon } from "../icons.js";
import { button, iconButton, panelHead, row } from "../components/parts.js";

const TYPING_MS = 250;

export function placesView(app) {
  const el = h("div", { class: "places" });
  const card = (p) => {
    const hour = p.hours[0], day = today(app.days(p)?.days);
    return h("li", { class: "place-pill", "data-on": app.current()?.id === p.id && "true" },
      h("button", { class: "place-pill__open", type: "button", "data-focus": `p${p.id}`, onclick: () => app.choose({ id: p.id }) },
        h("span", { class: "place-pill__icon" }, hour && icon(hour.condition, { isDay: hour.is_day })),
        h("span", { class: "row__text" }, h("strong", { class: "place-pill__name" }, app.nameOf(p)), h("span", null, p.headline ? headlineText(p.headline, "place") : hour ? conditionName(hour.condition, hour.is_day) : "No forecast right now"), day && h("span", null, `${degrees(day.high)} ${degrees(day.low)}`)),
        hour && h("span", { class: "place-pill__now" }, degrees(hour.temperature))),
      p.role !== "here" && iconButton("edit", `Edit ${p.name}`, () => app.go("editPlace", { id: p.id })),
      p.role !== "here" && iconButton("close", `Remove ${p.name}`, () => app.act(async () => { await app.api.removePlace(p.id); await app.reload(); app.say(`${p.name} removed.`); })));
  };
  return {
    el,
    update({ server }) {
      const here = server.places.find((p) => p.role === "here"), saved = server.places.filter((p) => p.role !== "here");
      app.fill(el, panelHead("Places", app.back),
        h("h2", { class: "places__head" }, icon("locate"), here && !app.state.position ? "Last known location" : "Current location"),
        here ? h("ul", { class: "places__list" }, card(here)) : h("div", { class: "actions" }, button("Use my location", app.locate)),
        saved.length > 0 && [h("h2", { class: "places__head" }, icon("pin"), "Saved places"), h("ul", { class: "places__list" }, saved.map(card))],
        h("button", { class: "fab", type: "button", "aria-label": "Search for a place", title: "Search for a place", "data-focus": "fab", onclick: () => app.go("lookup") }, icon("search")));
    },
  };
}

export function lookupView(app) {
  const session = crypto.randomUUID();
  let timer, asked = 0;
  const input = h("input", { class: "search__input", type: "search", placeholder: "Search for a place", "aria-label": "Place name", autocomplete: "off", enterkeyhint: "search" });
  const results = h("div", { class: "list", role: "listbox", "aria-label": "Suggestions" });
  const open = (f) => app.act(async () => {
    const place = f.ref ? { name: f.name, ...(await app.api.resolve(f.ref, session)) } : { name: f.name, lat: f.lat, lon: f.lon };
    app.choose({ place });
  });
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const mine = ++asked, q = input.value.trim();
    if (q.length < 2) return results.replaceChildren();
    timer = setTimeout(async () => {
      try {
        const found = await app.api.search(q, app.current(), session);
        if (mine !== asked) return;
        results.replaceChildren(...found.map((f, i) => row({ key: `r${i}`, glyph: "pin", title: f.name, detail: f.detail, onclick: () => open(f) })));
        if (!found.length) results.replaceChildren(h("p", { class: "quiet" }, "Nothing by that name. Check the spelling, or pin it in Map Mode."));
      } catch (e) { if (mine === asked) app.say(e.message); }
    }, TYPING_MS);
  });
  input.addEventListener("keydown", (e) => e.key === "Enter" && results.querySelector("button")?.click());
  return {
    el: h("div", { class: "places" }, h("div", { class: "search" }, iconButton("back", "Back", app.back), input, icon("search")), results),
    start: () => input.focus(),
    leave: () => { asked++; clearTimeout(timer); },
    update() {},
  };
}
