import { h, mount } from "../dom.js";
import { formatTime } from "../format.js";

// High-priority banners for Movement Plan alerts. They stay until dismissed.
export function alertBanners(el, actions) {
  return {
    update(state) {
      mount(el, state.alerts.map((a) => h("section", { class: `alert-banner alert-banner--${a.level}`, "aria-label": "Weather alert" },
        h("p", { class: "alert-banner__title" }, a.simulated ? `[Simulated] ${a.title}` : a.title),
        h("p", { class: "alert-banner__body" }, a.body),
        h("p", { class: "alert-banner__meta" }, `${a.kind === "shift" ? "Sudden shift" : "Scheduled rain"} · ${formatTime(a.created_at, state.city?.timezone)}`),
        h("button", { type: "button", class: "alert-banner__dismiss", onClick: () => actions.dismissAlert(a.id) }, "Dismiss"),
      )));
    },
  };
}
