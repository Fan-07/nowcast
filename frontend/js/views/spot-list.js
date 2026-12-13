import { h, mount } from "../dom.js";
import { formatValue, spotLabel } from "../format.js";

// Every spot in the city at a glance: risk, current temperature, agreement and active events.
export function spotList(el, actions) {
  return {
    update(state) {
      if (!state.city) return mount(el, h("h2", {}, "Spots"), h("p", { class: "muted" }, "Search for a city to begin."));
      const rows = state.overview?.spots ?? [];
      mount(el,
        h("h2", {}, "Spots"),
        h("ul", { class: "spot-list" }, rows.map((row) => {
          const risk = row.assessment?.risk_level;
          return h("li", {}, h("button", {
            type: "button", class: "spot-row", "aria-current": row.spot.id === state.selectedId ? "true" : "false",
            onClick: () => actions.selectSpot(row.spot.id),
          },
            h("span", {}, spotLabel(row.spot)),
            h("span", { class: "spot-row__meta" },
              row.has_data
                ? [formatValue(row.now?.temperature_2m, "°C"), " · agreement ", formatValue(row.consensus_score, "%"),
                   row.active_events ? ` · ${row.active_events} shift${row.active_events > 1 ? "s" : ""}` : ""]
                : "Waiting for data"),
            h("span", { class: `risk risk--${risk ?? "none"}` }, risk ?? ""),
          ));
        })),
      );
    },
  };
}
