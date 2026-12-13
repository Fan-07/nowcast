import { h, mount } from "../dom.js";
import {
  formatEta, formatTime, formatValue, methodLabel, SIGNAL_NAMES, sourceTable, spotLabel,
} from "../format.js";

function fact(label, value) {
  return h("div", { class: "fact" }, h("div", { class: "fact__value" }, value), h("div", { class: "fact__label" }, label));
}

function assessmentBlock(a) {
  if (!a) return h("p", { class: "muted" }, "Waiting for data.");
  const failed = a.runs.filter((r) => !r.ok);
  return h("div", { class: "assessment" },
    h("p", { class: "summary" }, a.actionable_summary),
    h("div", { class: "facts" },
      fact("Risk", h("span", { class: `risk risk--${a.risk_level}` }, a.risk_level)),
      fact("Change", formatEta(a.shift_eta_minutes)),
      fact("Chance of rain", formatValue(a.rain_probability_adjusted, "%")),
    ),
    h("p", {}, a.source_discrepancy_note),
    h("p", { class: "muted" }, `From: ${methodLabel(a)}`,
      failed.length ? ` · not counted: ${failed.map((r) => `${r.model} (${r.error})`).join(", ")}` : ""),
  );
}

function shiftsBlock(events) {
  const active = events.filter((e) => e.status === "active");
  if (!active.length) return h("p", { class: "muted" }, "No sudden changes expected.");
  return h("ul", {}, active.map((e) => h("li", {},
    `${SIGNAL_NAMES[e.signal] ?? e.signal}: ${formatValue(e.change, e.unit)} over ${e.window_hours} h, ${formatEta(e.eta_minutes)}. `,
    `Shown by ${e.models_agree.map((m) => m.label).join(", ")}`,
    e.models_disagree.length ? `; not by ${e.models_disagree.join(", ")}.` : ".",
  )));
}

function consensusBlock(analysis) {
  const c = analysis.consensus;
  return h("div", {},
    h("p", {}, "Agreement: ", h("strong", {}, formatValue(c.consensus_score, "%")),
      c.sources.length ? ` across ${c.sources.join(", ")}` : ""),
    analysis.conflicts.length
      ? h("ul", {}, analysis.conflicts.map((x) => h("li", {}, x.text)))
      : h("p", { class: "muted" }, "No conflicts between sources."),
  );
}

function tableBlock(series, analysis) {
  const { hours, rows } = sourceTable(series, analysis);
  if (!rows.length) return null;
  return h("div", { class: "scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "Source"), h("th", {}, ""), hours.map((t) => h("th", {}, formatTime(t))))),
    h("tbody", {}, rows.map((r) => h("tr", {},
      h("td", {}, r.source), h("td", { class: "muted" }, r.label),
      r.cells.map((c) => h("td", { class: `num${c.flagged ? " cell--flag" : ""}`, title: c.flagged ? "Sudden change" : null },
        formatValue(c.value, c.unit))),
    ))),
  ));
}

// One spot in full: the advisory, sudden changes, agreement and every source side by side.
export function spotDetail(el, actions) {
  return {
    update(state) {
      const d = state.detail;
      if (!d) return mount(el, h("p", { class: "muted" }, state.city ? "Choose a spot." : ""));
      const analysis = d.analysis?.has_data ? d.analysis : null;
      mount(el,
        h("div", { class: "detail-head" },
          h("h2", {}, spotLabel(d.spot)),
          h("span", { class: "muted" }, `${d.spot.latitude.toFixed(3)}, ${d.spot.longitude.toFixed(3)}`),
          d.spot.kind === "pin" ? h("button", { type: "button", onClick: () => actions.deleteSpot(d.spot.id) }, "Remove pin") : null,
        ),
        assessmentBlock(d.assessment),
        analysis && [
          h("h3", {}, "Sudden changes"), shiftsBlock(d.events),
          h("h3", {}, "Sources"), consensusBlock(analysis), tableBlock(d.series, analysis),
        ],
      );
    },
  };
}
