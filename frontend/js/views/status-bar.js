import { h, mount } from "../dom.js";
import { formatAgo } from "../format.js";

const NAMES = { open_meteo: "Open-Meteo", weatherapi: "WeatherAPI", openweathermap: "OpenWeatherMap" };

// Where the data came from and whether each source and the local models are working.
export function statusBar(el, actions) {
  return {
    update(state) {
      const s = state.status;
      if (!s) return mount(el, state.error ? h("span", { class: "error" }, state.error) : "");
      const sources = Object.entries(s.sources).map(([name, st]) =>
        `${NAMES[name] ?? name} ${st.ok === false ? `failing (${st.error})` : st.ok ? "ok" : "waiting"}`);
      const round = s.models.last_round;
      const models = !s.models.enabled ? "local models off"
        : !round ? `local models: ${s.models.configured.length} configured`
        : `local models: ${round.models.filter((m) => m.ok).length} of ${round.models.length} answered`;
      mount(el,
        `Updated ${formatAgo(s.last_refresh)} · ${sources.join(" · ")} · ${models} `,
        h("button", { type: "button", onClick: actions.refresh }, "Refresh now"),
        state.error ? h("span", { class: "error" }, ` ${state.error}`) : null,
      );
    },
  };
}
