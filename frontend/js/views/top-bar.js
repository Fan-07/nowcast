import { h, mount } from "../dom.js";
import { formatAgo, formatTime, modelPills } from "../format.js";
import { cityPicker } from "./city-picker.js";

// City switcher, model status pills, last poll, Force Refresh, Simulate, notification settings.
export function topBar(el, actions) {
  const picker = h("div", { class: "city-picker" });
  const pills = h("div", { class: "top-bar__group", "aria-label": "Local models" });
  const poll = h("span", { class: "muted" });
  const refresh = h("button", { type: "button", onClick: actions.refresh }, "Force Refresh");
  const simulate = h("button", { type: "button", class: "button--alert", onClick: actions.simulate }, "Simulate Sudden Rain Shift");
  const notify = h("button", { type: "button", class: "button--quiet", onClick: actions.enableNotifications });
  const chimeBox = h("input", { type: "checkbox", onChange: (e) => actions.setChime(e.target.checked) });
  const error = h("span", { class: "error", role: "status" });

  mount(el,
    h("h1", { class: "top-bar__title" }, "Nowcast"),
    picker,
    pills,
    h("span", { class: "top-bar__spacer" }),
    h("div", { class: "top-bar__group" }, poll, refresh, simulate, notify,
      h("label", { class: "toggle" }, chimeBox, "Chime")),
    error,
  );
  const cities = cityPicker(picker, actions);

  return {
    update(state) {
      cities.update(state);
      const s = state.status;
      const list = modelPills(s?.models);
      mount(pills, s?.models && !s.models.enabled
        ? h("span", { class: "pill" }, "Local models off")
        : list.map((p) => h("span", { class: `pill pill--${p.state}`, title: p.title }, `${p.name} · ${p.state}`)));
      poll.textContent = s?.last_refresh
        ? `Last poll ${formatTime(s.last_refresh, state.city?.timezone)} (${formatAgo(s.last_refresh)})`
        : "Not polled yet";
      refresh.disabled = state.refreshing || !state.city;
      refresh.textContent = state.refreshing ? "Refreshing…" : "Force Refresh";
      simulate.disabled = !state.city;
      notify.hidden = state.notificationPermission === "unsupported";
      notify.disabled = state.notificationPermission !== "default";
      notify.textContent = {
        granted: "Notifications on", denied: "Notifications blocked", default: "Enable notifications",
      }[state.notificationPermission] ?? "";
      chimeBox.checked = state.chime;
      error.textContent = state.error ?? (state.live === false ? "Live alerts reconnecting…" : "");
    },
  };
}
