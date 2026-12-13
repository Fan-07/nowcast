import { h, mount } from "../dom.js";
import { formatTime, windowBadge } from "../format.js";

const SOURCE_TEXT = { rules: "forecast sources", ensemble: "local models", simulated: "simulation" };

// Today's stops with transit legs between them, each with a live weather badge.
export function planTimeline(el, actions) {
  let editing = null; // the stop being edited, or null when adding
  const time = h("input", { type: "time", required: true, id: "plan-time" });
  const place = h("select", { required: true, id: "plan-place" });
  const label = h("input", { type: "text", maxlength: 60, placeholder: "e.g. Commute", id: "plan-label" });
  const stay = h("input", { type: "number", min: 5, max: 720, step: 5, value: 60, required: true, id: "plan-stay" });
  const submit = h("button", { type: "submit", class: "button--primary" }, "Add stop");
  const cancel = h("button", { type: "button", hidden: true, onClick: () => reset() }, "Cancel");
  const form = h("form", { class: "plan-form", onSubmit: async (e) => {
    e.preventDefault();
    const stop = { time: time.value, spot_id: Number(place.value), label: label.value, stay_minutes: Number(stay.value) };
    const ok = await (editing ? actions.editStop(editing.id, stop) : actions.addStop(stop));
    if (ok) reset();
  } },
    h("label", { for: "plan-time" }, "Time"), time,
    h("label", { for: "plan-place" }, "Place"), place,
    h("label", { for: "plan-label" }, "Note"), label,
    h("label", { for: "plan-stay" }, "Stay (min)"), stay,
    h("div", { class: "plan-form__actions" }, submit, cancel),
  );
  const heading = h("span", { class: "muted" });
  const list = h("ol", { class: "timeline", "aria-label": "Today's plan" });
  mount(el, h("div", { class: "panel__head" }, h("h2", {}, "Movement plan"), heading), form, list);

  function reset() {
    editing = null;
    form.reset();
    stay.value = 60;
    submit.textContent = "Add stop";
    cancel.hidden = true;
  }

  function edit(stop) {
    editing = stop;
    time.value = stop.time;
    place.value = String(stop.spot_id ?? "");
    label.value = stop.label;
    stay.value = stop.stay_minutes;
    submit.textContent = "Save stop";
    cancel.hidden = false;
    time.focus();
  }

  return {
    update(state) {
      const spots = state.overview?.spots.map((r) => r.spot) ?? [];
      const chosen = place.value;
      mount(place, spots.map((s) => h("option", { value: s.id }, s.name)));
      if (chosen && spots.some((s) => String(s.id) === chosen)) place.value = chosen;
      form.hidden = !state.city;

      const plan = state.plan;
      if (!plan) {
        heading.textContent = "";
        return mount(list, state.city ? h("li", { class: "muted" }, "Loading…") : null);
      }
      const tz = plan.timezone;
      heading.textContent = `${plan.date} · ${tz}`;
      const stops = new Map(plan.stops.map((s) => [s.id, s]));
      if (!plan.windows.length) return mount(list, h("li", { class: "muted" }, "No stops today. Add one above."));
      mount(list, plan.windows.map((w) => {
        const badge = windowBadge(w.status);
        const stop = w.kind === "stop" ? stops.get(w.stop_ids[0]) : null;
        const detail = w.wet
          ? `${w.level} from ${formatTime(w.wet_from, tz)} (${SOURCE_TEXT[w.source] ?? w.source})`
          : null;
        return h("li", { class: `timeline__item timeline__item--${w.kind}` },
          h("span", { class: "timeline__time" }, `${formatTime(w.start, tz)}–${formatTime(w.end, tz)}`),
          h("span", {}, w.kind === "leg" ? `Transit: ${w.title}` : w.title),
          h("span", { class: "timeline__actions" },
            h("span", { class: `badge badge--${badge.tone}` }, badge.text),
            stop ? [
              h("button", { type: "button", class: "button--quiet", onClick: () => edit(stop) }, "Edit"),
              h("button", { type: "button", class: "button--quiet", onClick: () => actions.deleteStop(stop.id) }, "Delete"),
            ] : null,
          ),
          detail ? h("span", { class: "timeline__detail" }, detail) : null,
        );
      }));
    },
  };
}
