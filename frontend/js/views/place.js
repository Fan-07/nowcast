import { h } from "../dom.js";
import { clock, compass, conditionName, degrees, hourName, rank } from "../format.js";
import { button, field, formPanel, headlineLine, iconButton, panelHead, days } from "../components/parts.js";
import { createTimeline, level } from "../components/timeline.js";

/** params: { id } for a saved place, { place } for one that isn't saved. */
export function placeView(app, params) {
  let at = 0, loaded = null, failed = null;
  const timeline = createTimeline({ label: "Hour", onPick: (i) => { at = i; app.refresh(); } });
  const top = h("div", { class: "stack" }), bottom = h("div", { class: "stack" });
  const el = h("div", { class: "panel" }, top, timeline.el, bottom);
  const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const place = () => (params.id ? app.state.server.places.find((p) => p.id === params.id) : loaded && { ...params.place, ...loaded, timezone: timeZone });

  const directions = (p) => {
    const start = app.startFor(p), end = { name: p.name, lat: p.lat, lon: p.lon };
    if (start) return app.go("route", { stops: [start, end] });
    app.go("find", { title: "Start from here", use: (from) => app.go("route", { stops: [from, end] }, true) });
  };
  const save = () => app.act(async () => {
    const saved = await app.api.addPlace(params.place);
    await app.reload();
    app.go("place", { id: saved.id }, true);
  });

  return {
    el,
    map: () => ({ places: true, at, extra: !params.id && loaded ? { ...params.place, hours: loaded.hours } : null }),
    start() {
      const target = params.place ?? place();
      if (target) app.map.fly(target);
      if (params.place) app.api.forecast(params.place).then((f) => { loaded = f; app.refresh(); }, (e) => { failed = e.message; app.refresh(); });
    },
    update() {
      const p = place();
      if (params.id && !p) return app.home();
      const hour = p?.hours[(at = Math.min(at, Math.max(0, (p?.hours.length ?? 1) - 1)))];
      timeline.el.hidden = !hour;
      if (!hour) {
        app.fill(top, panelHead(p?.name ?? params.place.name, app.back), h("p", { class: "quiet" }, failed ?? "Getting the weather…"));
        return app.fill(bottom);
      }
      timeline.update(p.hours.map((x, i) => ({
        level: level(x.chance, rank(x.condition)), condition: x.condition,
        tick: i === 0 ? "Now" : i % 6 === 0 && i < p.hours.length - 2 ? hourName(x.at, p.timezone) : null,
        text: `${i ? clock(x.at, p.timezone) : "Now"}: ${conditionName(x.condition, x.is_day)}, ${degrees(x.temperature)}, ${x.chance ?? 0}% chance of rain`,
      })), at);
      app.fill(top,
        panelHead(p.name, app.back, params.id && p.role !== "here" && iconButton("star", "Edit place", () => app.go("editPlace", { id: p.id }), { "data-on": "true" }), !params.id && iconButton("star", "Save place", save)),
        h("div", { class: "now" }, h("p", { class: "now__temperature" }, degrees(hour.temperature)),
          h("p", { class: "now__condition" }, conditionName(hour.condition, hour.is_day), h("span", { class: "now__time" }, at ? `at ${clock(hour.at, p.timezone)}` : "now"))),
        headlineLine(p.headline, "place"),
        h("p", { class: "caption" }, h("span", null, "Chance of rain"), h("span", null, `${hour.chance ?? 0}%`)));
      app.fill(bottom,
        h("div", { class: "actions" }, p.role !== "here" && button("Directions", () => directions(p), true), params.id && button("Alert me", () => app.go("watch", { id: p.id }))),
        h("details", { class: "more", "data-focus": "more" }, h("summary", null, "More"), h("dl", { class: "facts" }, facts(hour).map(([k, v]) => h("div", null, h("dt", null, k), h("dd", null, v))))));
    },
  };
}

const facts = (x) => [
  ["Feels like", degrees(x.feels_like)],
  ["Wind", x.wind != null && `${x.wind} km/h${x.wind_from == null ? "" : ` from ${compass(x.wind_from)}`}`],
  ["Gusts", x.gusts != null && `${x.gusts} km/h`],
  ["Humidity", x.humidity != null && `${x.humidity}%`],
  ["UV index", x.uv != null && `${x.uv}`],
  ["Pressure", x.pressure != null && `${x.pressure} hPa`],
  ["Visibility", x.visibility_km != null && `${x.visibility_km} km`],
].filter(([, v]) => v);

export function editPlaceView(app, { id }) {
  const place = app.state.server.places.find((p) => p.id === id);
  const option = (value, text) => h("option", { value, selected: place.role === value }, text);
  return {
    map: () => ({ places: true }),
    update() {},
    ...formPanel({
      title: "Edit place", action: "Save", onBack: app.back,
      fields: [
        field("Name", h("input", { class: "input", name: "name", value: place.name, required: true, maxlength: 80, pattern: ".*\\S.*" })),
        field("This is", h("select", { class: "input", name: "role" }, option("", "A saved place"), option("home", "Home"), option("work", "Work"))),
      ],
      onSave: ({ name, role }) => app.act(async () => { await app.api.editPlace(id, name, role); await app.reload(); app.back(); }),
      danger: button("Remove place", () => app.act(async () => { await app.api.removePlace(id); await app.reload(); app.home(); })),
    }),
  };
}

const KINDS = { any: "Any bad weather", rain: "Rain", storm: "Thunderstorms", snow: "Snow", wind: "Strong wind", cloud: "Heavy cloud" };
export const watchName = (kind) => KINDS[kind];

export function watchView(app, { id }) {
  const place = app.state.server.places.find((p) => p.id === id);
  return {
    map: () => ({ places: true }),
    update() {},
    ...formPanel({
      title: `Alert me at ${place.name}`, action: "Set alert", onBack: app.back,
      fields: [
        field("About", h("select", { class: "input", name: "kind" }, Object.entries(KINDS).map(([value, text]) => h("option", { value }, text)))),
        h("div", { class: "pair" }, field("From", h("input", { class: "input", type: "time", name: "start", value: "17:00", required: true })), field("Until", h("input", { class: "input", type: "time", name: "finish", value: "19:00", required: true }))),
        days(),
      ],
      onSave: (watch) => app.act(async () => {
        app.allowNotifications();
        await app.api.addWatch({ ...watch, place_id: id });
        await app.reload();
        app.back();
        app.say(`Alert set for ${place.name}.`);
      }),
    }),
  };
}
