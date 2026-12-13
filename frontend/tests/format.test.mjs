import assert from "node:assert/strict";
import { test } from "node:test";
import { covering, formatEta, formatValue, sourceTable } from "../js/format.js";

test("eta wording", () => {
  assert.equal(formatEta(null), "—");
  assert.equal(formatEta(0), "now");
  assert.equal(formatEta(45), "in 45 min");
  assert.equal(formatEta(90), "in 1 h 30 min");
  assert.equal(formatEta(120), "in 2 h");
});

test("values", () => {
  assert.equal(formatValue(null, "mm/h"), "—");
  assert.equal(formatValue(80, "%"), "80%");
  assert.equal(formatValue(1.25, "mm/h"), "1.3 mm/h");
  assert.equal(formatValue(3.0, "hPa"), "3 hPa");
});

test("three-hourly source covers each hour in its step", () => {
  const s = { step_minutes: 180, hourly: [{ valid_at: 10800, x: 1 }] };
  assert.equal(covering(s, 3600).x, 1);
  assert.equal(covering(s, 10800).x, 1);
  assert.equal(covering(s, 14400), null);
});

test("source table marks flagged cells", () => {
  const series = [{ key: "open_meteo:icon", label: "ICON", step_minutes: 60, hourly: [
    { valid_at: 3600, surface_pressure: 1009, precipitation: null },
    { valid_at: 7200, surface_pressure: 1007 },
  ] }];
  const analysis = {
    consensus: { hours: [{ valid_at: 3600 }, { valid_at: 7200 }] },
    deltas: [{ series_key: "open_meteo:icon", signal: "pressure", valid_at: 7200, flagged: true }],
  };
  const { hours, rows } = sourceTable(series, analysis);
  assert.deepEqual(hours, [3600, 7200]);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].label, "Pressure");
  assert.deepEqual(rows[0].cells.map((c) => c.flagged), [false, true]);
});

import { formatTime, modelPills, riskStatus, windowBadge } from "../js/format.js";

test("times are shown in the city's zone", () => {
  assert.equal(formatTime(1800000000, "UTC"), "08:00");
  assert.equal(formatTime(1800000000, "Asia/Kolkata"), "13:30");
  assert.match(formatTime(1800000000, "not/a-zone"), /^\d\d:\d\d$/);
});

test("risk and window colours", () => {
  assert.equal(riskStatus("severe"), "red");
  assert.equal(riskStatus(undefined), "neutral");
  assert.deepEqual(windowBadge("amber"), { tone: "amber", text: "Watch" });
  assert.deepEqual(windowBadge("later"), { tone: "neutral", text: "Not in range yet" });
});

test("model pills", () => {
  const models = {
    enabled: true, configured: ["qwen3:4b", "phi4-mini", "gemma3:4b"], installed: ["qwen3:4b", "phi4-mini:latest"],
    last_round: { models: [{ model: "qwen3:4b", ok: true, seconds: 3 }, { model: "phi4-mini", ok: false, error: "timed out" }] },
  };
  assert.deepEqual(modelPills(models).map((p) => p.state), ["online", "error", "offline"]);
  assert.deepEqual(modelPills({ ...models, installed: null }).map((p) => p.state), ["offline", "offline", "offline"]);
  assert.deepEqual(modelPills({ enabled: false }), []);
});

test("element builder flattens nested lists", async () => {
  const made = [];
  globalThis.Node = class {};
  globalThis.document = {
    createElement: (tag) => ({ tag, children: [], append(c) { this.children.push(c); }, setAttribute() {}, addEventListener() {} }),
  };
  const { h } = await import("../js/dom.js");
  const el = h("div", {}, ["a", ["b", ["c", null]]], false);
  made.push(...el.children);
  assert.deepEqual(made, ["a", "b", "c"]);
});
