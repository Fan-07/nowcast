// The cards of the weather screen.
import { h } from "../dom.js";
import { airWord, compass, humidityWord, pressureWord, uvWord, visibilityWord } from "../format.js";
import { icon } from "../icons.js";
import { iconButton } from "./parts.js";

export const cardHead = (glyph, title, ...side) => h("header", { class: "card__head" }, icon(glyph), h("h2", null, title), side);

/** A card that scrolls sideways. Kept across updates so its position is too. */
export function createStrip(glyph, title, label) {
  const move = (way) => list.scrollBy({ left: way * list.clientWidth * 0.8, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  const before = iconButton("back", `Earlier: ${label}`, () => move(-1)), after = iconButton("back", `Later: ${label}`, () => move(1), { "data-flip": "true" });
  const arrows = h("div", { class: "card__arrows" }, before, after);
  const list = h("ul", { class: "strip", tabindex: "0", "aria-label": title });
  const ends = () => {
    arrows.hidden = list.scrollWidth <= list.clientWidth + 4;
    before.disabled = list.scrollLeft < 4;
    after.disabled = list.scrollLeft > list.scrollWidth - list.clientWidth - 4;
  };
  list.addEventListener("scroll", ends, { passive: true });
  new ResizeObserver(ends).observe(list);
  let looks = "";
  return {
    el: h("section", { class: "card" }, cardHead(glyph, title, arrows), list),
    /** items: what each entry shows, as plain data; draw turns one into its contents. */
    update(items, draw) {
      const key = JSON.stringify(items);
      if (key === looks) return;
      looks = key;
      list.replaceChildren(...items.map(draw));
      ends();
    },
  };
}

/** A row of dots, lit up to `part` (0 to 1) of the way. */
export const dots = (count, part, condition) =>
  h("span", { class: "dots", "data-condition": condition, "aria-hidden": "true" }, Array.from({ length: count }, (_, i) => h("span", { class: "dots__dot", "data-lit": i < Math.round(part * count) })));

const METER = 14;
const tile = (glyph, title, value, unit, note, part) =>
  h("section", { class: "tile" }, h("h2", { class: "tile__title" }, icon(glyph), title),
    h("p", { class: "tile__value" }, `${value}`, unit && h("span", null, unit)),
    dots(METER, Math.max(1 / METER, Math.min(1, part))), h("p", { class: "tile__note" }, note));

/** One tile for each reading with something to say: no rain, no sun or no data means no tile. */
export function tiles(hour, day, air) {
  return [
    day?.rain > 0 && tile("umbrella", "Rain today", day.rain < 0.1 ? "<0.1" : Math.round(day.rain * 10) / 10, "mm", "In total", day.rain / 30),
    hour.wind != null && tile("wind", "Wind", hour.wind, "km/h", hour.wind_from == null ? "Right now" : `From ${compass(hour.wind_from)}`, hour.wind / 60),
    hour.humidity != null && tile("humidity", "Humidity", hour.humidity, "%", humidityWord(hour.humidity), hour.humidity / 100),
    air != null && tile("air", "Air quality", air, "", airWord(air), air / 300),
    hour.uv > 0 && tile("uv", "UV index", hour.uv, "", uvWord(hour.uv), hour.uv / 11),
    hour.pressure != null && tile("pressure", "Pressure", hour.pressure, "hPa", pressureWord(hour.pressure), (hour.pressure - 970) / 80),
    hour.visibility_km != null && tile("visibility", "Visibility", hour.visibility_km, "km", visibilityWord(hour.visibility_km), hour.visibility_km / 20),
  ].filter(Boolean);
}
