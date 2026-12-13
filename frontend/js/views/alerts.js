import { h } from "../dom.js";
import { clockText, dayList, headlineText } from "../format.js";
import { icon } from "../icons.js";
import { button, iconButton, panelHead } from "../components/parts.js";
import { chimeOn, notificationState, setChime } from "../notifications.js";
import { watchName } from "./place.js";

const NOTIFICATIONS = { granted: "On", denied: "Blocked. Allow them in your browser's site settings.", unsupported: "Not available in this browser.", insecure: "Need the https address. Alerts still show here." };

export function alertsView(app) {
  const el = h("div", { class: "panel" });
  const item = (glyph, title, detail, action, condition) =>
    h("li", { class: "item", "data-condition": condition }, icon(glyph), h("span", { class: "row__text" }, h("span", { class: "row__title" }, title), h("span", { class: "row__detail" }, detail)), action);
  return {
    el,
    map: () => ({ places: true }),
    update({ server }) {
      const { alerts, watches, places } = server, permission = notificationState();
      app.fill(el, panelHead("Alerts", app.back),
        alerts.length ? h("ul", { class: "list" }, alerts.map((a) => item(a.headline.kind, headlineText(a.headline, a.subject), a.label, iconButton("close", "Dismiss", () => app.dismiss(a.id)), a.headline.kind)))
          : h("p", { class: "quiet" }, "Nothing on the way. Saved places and trips are checked for you while Nowcast is open."),
        watches.length > 0 && [h("h2", null, "Your times"), h("ul", { class: "list" }, watches.map((w) => item("bell", `${watchName(w.kind)}, ${clockText(w.start)} to ${clockText(w.finish)}`, `${places.find((p) => p.id === w.place_id)?.name ?? ""}, ${dayList(w.days).toLowerCase()}`,
          iconButton("close", "Remove this alert", () => app.act(async () => { await app.api.removeWatch(w.id); await app.reload(); })))))],
        h("h2", null, "How to tell you"),
        h("ul", { class: "list" },
          item("bell", "Notifications", NOTIFICATIONS[permission] ?? "Off", permission === "default" && button("Turn on", async () => { await app.allowNotifications(); app.refresh(); })),
          item("bell", "Sound", chimeOn() ? "On" : "Off", button(chimeOn() ? "Turn off" : "Turn on ", () => { setChime(!chimeOn()); app.refresh(); }))),
        h("div", { class: "actions" }, button("Send a test alert", () => app.act(async () => { await app.allowNotifications(); await app.api.testAlert(); await app.reload(); }))));
    },
  };
}
