import { h, mount } from "../dom.js";
import {
  formatEta, formatTime, formatValue, methodLabel, riskStatus, sourceTable, spotLabel,
} from "../format.js";

function verdict(a) {
  return [
    h("div", { class: "model-card__facts" },
      h("span", { class: `badge badge--${riskStatus(a.risk_level)}` }, a.risk_level),
      h("span", {}, `Shift ${formatEta(a.shift_eta_minutes)}`),
      h("span", {}, `Rain ${formatValue(a.rain_probability_adjusted, "%")}`),
    ),
    h("p", {}, a.actionable_summary),
    h("p", { class: "muted" }, a.source_discrepancy_note),
  ];
}

function modelCard(run) {
  return h("article", { class: `card model-card${run.ok ? "" : " model-card--failed"}` },
    h("div", { class: "model-card__head" },
      h("h3", {}, run.model),
      h("span", { class: "muted" }, `weight ${run.weight} · ${run.seconds} s`),
    ),
    run.ok ? verdict(run.answer) : h("p", { class: "error" }, `Not counted: ${run.error}`),
  );
}

function sourcesTable(series, analysis, tz) {
  const { hours, rows } = sourceTable(series, analysis);
  if (!rows.length) return null;
  return h("details", {},
    h("summary", {}, "Every source, hour by hour"),
    h("div", { class: "scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Source"), h("th", {}, ""), hours.map((t) => h("th", {}, formatTime(t, tz))))),
      h("tbody", {}, rows.map((r) => h("tr", {},
        h("td", {}, r.source), h("td", { class: "muted" }, r.label),
        r.cells.map((c) => h("td", { class: `numeric${c.flagged ? " cell--flag" : ""}`, title: c.flagged ? "Sudden change" : null },
          formatValue(c.value, c.unit))),
      ))),
    )),
  );
}

// What each local model concluded for the selected spot, next to the rules and the final nowcast.
export function consensusFeed(el) {
  return {
    update(state) {
      const d = state.detail;
      const head = h("div", { class: "panel__head" },
        h("h2", {}, "AI consensus"),
        d ? h("span", { class: "muted" }, spotLabel(d.spot)) : null);
      if (!d || !d.analysis?.has_data || !d.assessment) {
        return mount(el, head, h("p", { class: "muted" }, d ? "Waiting for data." : "Choose a spot."));
      }
      const final = d.assessment;
      const runs = final.runs ?? [];
      const models = state.status?.models;
      const note = !models?.enabled ? "Local models are turned off; the rules decide."
        : runs.length ? null : "Local models haven't answered for this update yet; the rules decide for now.";
      const analysis = d.analysis;
      mount(el, head,
        h("div", { class: "model-grid" },
          h("article", { class: "card model-card model-card--final" },
            h("div", { class: "model-card__head" }, h("h3", {}, "Final nowcast"), h("span", { class: "muted" }, methodLabel(final))),
            verdict(final)),
          h("article", { class: "card model-card" },
            h("div", { class: "model-card__head" }, h("h3", {}, "Deterministic rules"), h("span", { class: "muted" }, "floor")),
            verdict(analysis.rules)),
          runs.map(modelCard),
        ),
        note ? h("p", { class: "muted" }, note) : null,
        h("div", { class: "conflicts" },
          h("p", {}, "Source agreement ", h("strong", {}, formatValue(analysis.consensus.consensus_score, "%")),
            analysis.consensus.sources.length ? ` across ${analysis.consensus.sources.join(", ")}` : ""),
          analysis.conflicts.map((c) => h("p", {}, c.text)),
        ),
        sourcesTable(d.series, analysis, state.city?.timezone),
      );
    },
  };
}
