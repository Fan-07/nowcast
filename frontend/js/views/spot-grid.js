import { h, mount } from "../dom.js";
import {
  describeWeather, formatTime, formatValue, riskStatus, shiftText, spotLabel,
} from "../format.js";
import { spotMap } from "./map.js";

function card(row, state, actions) {
  const tz = state.city?.timezone;
  const now = row.now;
  const risk = row.assessment?.risk_level;
  return h("li", {}, h("button", {
    type: "button", class: "card spot-card", "aria-pressed": row.spot.id === state.selectedId ? "true" : "false",
    onClick: () => actions.selectSpot(row.spot.id),
  },
    h("div", { class: "spot-card__head" },
      h("h3", {}, spotLabel(row.spot)),
      risk ? h("span", { class: `badge badge--${riskStatus(risk)}` }, risk) : null,
    ),
    row.has_data
      ? [
          h("div", { class: "spot-card__now" },
            h("span", { class: "spot-card__temp" }, formatValue(now?.temperature_2m, "°C")),
            h("span", { class: "muted" }, describeWeather(now?.weather_code)),
          ),
          h("p", { class: "muted" },
            `Rain ${formatValue(now?.precipitation, "mm/h")} · gusts ${formatValue(now?.wind_gusts_10m, "km/h")}`),
          h("ol", { class: "hour-strip", "aria-label": "Next four hours" }, row.hourly_risk.map((hr) =>
            h("li", {
              class: `badge badge--${riskStatus(hr.level)}`,
              title: `${formatTime(hr.valid_at - 3600, tz)}–${formatTime(hr.valid_at, tz)}: ${hr.level}`,
            }, formatTime(hr.valid_at - 3600, tz)))),
          h("p", { class: "muted" }, `Agreement ${formatValue(row.consensus_score, "%")}`),
          row.shifts.map((s) => h("p", { class: "spot-card__shift" }, shiftText(s))),
        ]
      : h("p", { class: "muted" }, "Waiting for data"),
  ));
}

// Current weather and the next 1–4 hours for every spot in the city, with source agreement.
export function spotGrid(el, actions) {
  const mapEl = h("div", { class: "map", "aria-label": "Map of spots" });
  const grid = h("ul", { class: "spot-grid" });
  const empty = h("p", { class: "muted" }, "Search for a city to begin.");
  mount(el,
    h("div", { class: "panel__head" }, h("h2", {}, "City & spots"), h("span", { class: "muted" }, "Click the map to pin a spot")),
    mapEl, empty, grid);
  const map = spotMap(mapEl, actions);

  return {
    update(state) {
      map.update(state);
      empty.hidden = Boolean(state.city);
      mount(grid, (state.overview?.spots ?? []).map((row) => card(row, state, actions)));
    },
  };
}
