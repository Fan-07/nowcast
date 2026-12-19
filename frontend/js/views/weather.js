// The home screen: the weather at one place, top to bottom.
import { h, s } from "../dom.js";
import { clock, conditionName, dayDate, dayName, degrees, headlineText, hourName, rank, today } from "../format.js";
import { icon } from "../icons.js";
import { cardHead, createStrip, dots, tiles } from "../components/cards.js";
import { button, iconButton, row } from "../components/parts.js";
import { createTimeline, level } from "../components/timeline.js";
import { planCard } from "../components/plan.js";
import { placeGlyph, tripRow, weatherSide } from "./explore.js";

const LIKELY = 50; // % chance of rain worth a sentence
const GRAPH_W = 58, GRAPH_H = 40; // one hour's share of the temperature curve, about its size on screen

/** One hour's piece of the temperature curve. Each piece runs from halfway to the hour before
 * to halfway to the hour after, so the pieces meet smoothly whatever their width. */
function graph({ temperature, before, after, low, high }) {
  const y = (t) => GRAPH_H - 6 - ((t - low) / Math.max(1, high - low)) * (GRAPH_H - 14);
  const mid = y(temperature), start = (y(before) + mid) / 2, end = (y(after) + mid) / 2;
  return s("svg", { class: "hour__graph", viewBox: `0 0 ${GRAPH_W} ${GRAPH_H}`, preserveAspectRatio: "none", "aria-hidden": "true" },
    s("path", { d: `M0 ${start.toFixed(1)} Q${GRAPH_W / 2} ${mid.toFixed(1)} ${GRAPH_W} ${end.toFixed(1)}`, "vector-effect": "non-scaling-stroke" }),
    s("circle", { cx: GRAPH_W / 2, cy: ((start + 2 * mid + end) / 4).toFixed(1), r: 3 }));
}

export function weatherView(app) {
  let at = 0;
  const bar = h("header", { class: "bar" });
  const sky = h("p", { class: "hero__sky rise" }), name = h("p", { class: "hero__name rise" }, "Nowcast"), range = h("div", { class: "hero__range rise" });
  const mapPill = h("button", { class: "pill rise", type: "button", onclick: app.toMap }, "Map Mode");
  const news = h("div", { class: "cards__wide stack" });
  const hourly = createStrip("clock", "Hourly forecast", "hours"), daily = createStrip("calendar", "10-day forecast", "days");
  const rainHead = h("div"), rainFoot = h("div", { class: "stack" });
  const timeline = createTimeline({ label: "Hour", onPick: (i) => { at = i; app.refresh(); } });
  const rain = h("section", { class: "card card--half" }, rainHead, timeline.el, rainFoot);
  const trips = h("section", { class: "card card--half" });
  const readings = h("div", { class: "tiles" });
  const cards = h("div", { class: "cards rise" }, news, hourly.el, daily.el, rain, trips, readings);
  // A quiet moving backdrop for the sky right now: rain falls, snow drifts, the sun glows.
  const ambience = h("div", { class: "ambience", "aria-hidden": "true" });
  const el = h("div", { class: "weather-page" }, ambience, bar, h("div", { class: "hero" }, sky, name, mapPill, range), cards);

  const save = () => app.act(async () => {
    const saved = await app.api.addPlace(app.state.chosen.place);
    await app.reload();
    app.choose({ id: saved.id });
    app.say(`${saved.name} saved.`);
  });

  function drawBar(p) {
    app.fill(bar,
      iconButton("map", "Map Mode", app.toMap, { "data-focus": "map" }),
      h("div", { class: "bar__place" }, h("h1", null, p ? app.nameOf(p) : "Weather"),
        p && !p.id && app.state.chosen.rough ? h("p", null, "Roughly where you are")
          : p?.role === "here" && !app.state.position ? h("p", null, "Last known location") : p?.updated_at > 0 && h("p", null, `Updated ${clock(p.updated_at, p.timezone)}`)),
      p && !p.id && button("Save", save, true),
      app.locateButton(),
      iconButton("places", "Places", () => app.go("places"), { "data-focus": "places" }),
      iconButton("bell", "Alerts", () => app.go("alerts"), { "data-focus": "bell" }));
  }

  function drawNews(p) {
    const { alerts } = app.state.server;
    const told = alerts.some((a) => a.subject === `place:${p.id}`);
    app.fill(news,
      alerts.map((a) => h("section", { class: "card card--news", "data-condition": a.headline.kind },
        icon(a.headline.kind), h("div", { class: "row__text" }, h("h2", null, headlineText(a.headline, a.subject)), h("p", null, a.label)), iconButton("close", "Dismiss", () => app.dismiss(a.id)))),
      p.headline && !told && h("section", { class: "card card--news", "data-condition": p.headline.kind }, icon(p.headline.kind), h("h2", null, headlineText(p.headline, "place"))),
      app.state.server.plan && planCard(app, app.state.server.plan),
      app.state.update && h("section", { class: "card card--news" }, icon("download"),
        h("div", { class: "row__text" }, h("h2", null, `Nowcast ${app.state.update.version} is out`), h("p", null, "Install it over this one. Your places stay.")),
        button("Update", () => window.open(app.state.update.link, "_blank", "noopener"), true)));
    news.hidden = !news.children.length;
  }

  function drawRain(p) {
    const hour = p.hours[(at = Math.min(at, p.hours.length - 1))];
    const wet = p.hours.findIndex((x) => rank(x.condition) > 0 || x.chance >= LIKELY);
    const summary = wet < 0 ? `Nothing expected for ${p.hours.length} hours` : wet === 0 ? null : `${conditionName(rank(p.hours[wet].condition) ? p.hours[wet].condition : "rain")} likely around ${hourName(p.hours[wet].at, p.timezone)}`;
    app.fill(rainHead, cardHead("umbrella", "Chance of rain", h("strong", { class: "card__figure" }, `${hour.chance ?? 0}%`)), summary && h("p", { class: "quiet" }, summary));
    timeline.update(p.hours.map((x, i) => ({
      level: level(x.chance, rank(x.condition)), condition: x.condition,
      tick: i === 0 ? "Now" : i % 6 === 0 && i < p.hours.length - 2 ? hourName(x.at, p.timezone) : null,
      text: `${i ? hourName(x.at, p.timezone) : "Now"}: ${conditionName(x.condition, x.is_day)}, ${degrees(x.temperature)}, ${x.chance ?? 0}% chance of rain`,
    })), at);
    app.fill(rainFoot,
      h("p", { class: "card__reading" }, icon(hour.condition, { isDay: hour.is_day }), `${at ? hourName(hour.at, p.timezone) : "Now"}: ${conditionName(hour.condition, hour.is_day)}, ${degrees(hour.temperature)}`),
      p.id && h("div", { class: "actions" }, button("Alert me", () => app.go("watch", { id: p.id }))));
  }

  function drawTrips(p) {
    const saved = app.state.server.trips;
    const near = app.state.server.places.filter((to) => Math.hypot(to.lat - p.lat, to.lon - p.lon) > 0.002).slice(0, 3); // until a trip is saved
    const end = { name: p.name, lat: p.lat, lon: p.lon }, start = app.startFor(p);
    app.fill(trips, cardHead("road", "Trips"),
      saved.length > 0 ? h("div", { class: "list" }, saved.map((t) => tripRow(app, t)))
        : near.length > 0 ? h("div", { class: "list" }, near.map((to) => row({ key: `n${to.id}`, glyph: placeGlyph(to), title: `To ${app.nameOf(to)}`, side: weatherSide(to.hours[0]), onclick: () => app.go("route", { stops: [end, { name: to.name, lat: to.lat, lon: to.lon }] }) })))
          : h("p", { class: "quiet" }, "See the weather along a road before you set off."),
      h("div", { class: "actions" }, button("Directions", () => app.go("find", { title: "Go here", use: (to) => app.go("route", { stops: [end, to] }, true) })),
        p.role !== "here" && start && button(`To ${p.name}`, () => app.go("route", { stops: [start, end] }))));
  }

  return {
    el,
    update() {
      const p = app.current(), hour = p?.hours[0];
      drawBar(p);
      cards.hidden = range.hidden = !hour;
      ambience.dataset.sky = hour ? `${hour.condition}${hour.is_day ? "" : "-night"}` : "";
      if (!hour) {
        return app.fill(sky, p ? "Getting the weather…" : h("div", { class: "actions" },
          h("button", { class: "pill", type: "button", onclick: app.locate }, "Use my location"),
          h("button", { class: "pill", type: "button", onclick: () => app.go("places") }, "Choose a place")));
      }
      const found = app.days(p), day = today(found?.days);
      app.fill(sky, icon(hour.condition, { isDay: hour.is_day }), h("strong", null, degrees(hour.temperature)), conditionName(hour.condition, hour.is_day));
      app.fill(range, hour.feels_like != null && h("p", null, `Feels like ${degrees(hour.feels_like)}`), day && h("p", null, `High ${degrees(day.high)} · Low ${degrees(day.low)}`));
      drawNews(p);
      const wet = p.hours.some((x) => x.chance > 0);
      const temps = p.hours.map((x) => x.temperature ?? hour.temperature), low = Math.min(...temps), high = Math.max(...temps);
      hourly.update(p.hours.map((x, i) => ({ ...x, time: i ? hourName(x.at, p.timezone) : "Now", temperature: temps[i], before: temps[Math.max(0, i - 1)], after: temps[Math.min(temps.length - 1, i + 1)], low, high })), (x) =>
        h("li", { class: "hour" }, h("span", { class: "hour__time" }, x.time), icon(x.condition, { isDay: x.is_day }), h("span", { class: "visually-hidden" }, conditionName(x.condition, x.is_day)), h("strong", null, degrees(x.temperature)), graph(x), wet && h("span", { class: "hour__chance" }, `${x.chance ?? 0}%`)));
      const ahead = found?.days.slice(found.days.indexOf(day)) ?? [];
      daily.el.hidden = !ahead.length;
      daily.update(ahead.map((d) => ({ ...d, name: dayName(d.at, found.timezone), date: dayDate(d.at, found.timezone) })), (d) =>
        h("li", { class: "day" }, h("span", { class: "day__name" }, d.name), h("span", { class: "day__date" }, d.date), icon(d.condition), h("strong", null, degrees(d.high)), h("span", { class: "day__low" }, degrees(d.low)), d.chance >= 10 && dots(5, d.chance / 100, "rain"), h("span", { class: "visually-hidden" }, `${conditionName(d.condition)}, ${d.chance ?? 0}% chance of rain`)));
      drawRain(p);
      drawTrips(p);
      app.fill(readings, tiles(hour, day, found?.air));
    },
  };
}
