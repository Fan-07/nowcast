import assert from "node:assert/strict";
import { test } from "node:test";
import { dayList, degrees, distance, duration, headlineText, until, when } from "../js/format.js";

const NOW = 1797091200, MIN = 60;

test("time until something reads naturally", () => {
  for (const [min, text] of [[1, "now"], [12, "in 12 min"], [33, "in 35 min"], [90, "in 90 min"], [118, "in 2 hours"], [150, "in 2.5 hours"], [181, "in 3 hours"]])
    assert.equal(until(NOW + min * MIN, NOW), text);
});

test("headlines are plain sentences", () => {
  const h = (kind, min, phase = "starting") => ({ kind, phase, starts_at: NOW + min * MIN, ends_at: NOW + min * MIN });
  assert.equal(headlineText(h("rain", 120), "place:1", NOW), "Rain starting in 2 hours");
  assert.equal(headlineText(h("storm", 90), "trip:1", NOW), "Thunderstorms along your route in 90 min");
  assert.equal(headlineText(h("cloudy", 180), "place:1", NOW), "Heavy cloud cover in 3 hours");
  assert.equal(headlineText(h("rain", 60, "ending"), "place:1", NOW), "Rain easing in 60 min");
});

test("numbers are rounded for reading", () => {
  assert.equal(degrees(-3.4), "−3°");
  assert.equal(degrees(null), "–");
  assert.equal(duration(3 * 3600 + 120), "3 h 2 min");
  assert.deepEqual([47, 320, 4210, 18400].map(distance), ["50 m", "300 m", "4.2 km", "18 km"]);
});

test("days are grouped and other days are named", () => {
  assert.deepEqual(["0123456", "43210", "65", "20"].map(dayList), ["Every day", "Weekdays", "Weekends", "Mon, Wed"]);
  assert.equal(when(NOW + 3600, "UTC", NOW).length, 5);
  assert.match(when(NOW + 86400, "UTC", NOW), /^[A-Z][a-z]{2} \d\d:\d\d$/);
});
