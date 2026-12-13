// The movement plan being followed now: where it goes, the weather at each stop on arrival, and
// the way to end it. Shown on the weather screen and in Map Mode.
import { h } from "../dom.js";
import { MODES, clock } from "../format.js";
import { button, stopRow } from "./parts.js";
import { cardHead } from "./cards.js";

export function planCard(app, plan) {
  const at = plan.at_stops ?? [];
  const remove = (i) => app.act(async () => {
    const left = plan.stops.filter((_, k) => k !== i);
    await app.api.changePlan(left);
    await app.reload();
    app.say(left.length < 2 ? "Movement plan ended. Your saved trips and places are unchanged." : `${plan.stops[i].name} removed from the plan.`);
  });
  return h("section", { class: "card card--plan", "aria-label": "Movement plan" },
    cardHead(plan.mode, "Movement plan", h("span", { class: "chip" }, MODES[plan.mode])),
    h("p", { class: "plan__name" }, plan.name),
    h("ol", { class: "stops" }, plan.stops.map((s, i) => stopRow({
      key: `plan${i}`, name: s.name, weather: at[i],
      time: at[i] && `${i ? "Arrive" : "Leave"} ${clock(at[i].at)}`,
      onRemove: () => remove(i),
    }))),
    h("div", { class: "actions" },
      button("Directions", () => app.go("drive", { stops: plan.stops, mode: plan.mode })),
      h("button", { class: "button button--end", type: "button", "data-focus": "end-plan", onclick: app.endPlan }, "End Movement Plan")));
}
