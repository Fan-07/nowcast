import assert from "node:assert/strict";
import { test } from "node:test";
import { arrow, hazards, lineMetres, stopWeather, atMetres, locate, nextStep, stopsAhead, stretches, weatherAhead } from "../js/nav.js";

const KM = 1 / 111.195;
/** 10 km north, one point per km, 60 km/h; weather samples every 5 km. */
const route = {
  points: Array.from({ length: 11 }, (_, i) => [i * KM, 0]),
  metres: Array.from({ length: 11 }, (_, i) => i * 1000),
  seconds: Array.from({ length: 11 }, (_, i) => i * 60),
  stops: [0, 4, 10],
  samples: [0, 5, 10],
  steps: [{ index: 0, instruction: "Head out" }, { index: 4, instruction: "Turn left" }, { index: 10, instruction: "Arrive" }],
};
const weather = (...conditions) => ({ samples: conditions.map((condition) => ({ condition })) });
const close = (a, b, by = 1) => assert.ok(Math.abs(a - b) < by, `${a} is not ${b}`);

test("a position is snapped to the road", () => {
  const at = locate(route, [2.5 * KM, 0.0003]);
  close(at.metres, 2500); close(at.seconds, 150); close(at.offset, 33); close(at.heading, 0);
});

test("a road that doubles back keeps you on the stretch you were on", () => {
  const back = { ...route, points: [...route.points, ...route.points.slice(0, 10).reverse().map(([a, b]) => [a, b + 0.00001])],
    metres: Array.from({ length: 21 }, (_, i) => i * 1000), seconds: Array.from({ length: 21 }, (_, i) => i * 60) };
  close(locate(back, [3 * KM, 0.00001], { metres: 16800 }).metres, 17000);
  close(locate(back, [3 * KM, 0.00001], { metres: 2900 }).metres, 3000);
});

test("a distance along the road gives the same answer", () => {
  const at = atMetres(route, 7250);
  close(at.lat, 7.25 * KM, 1e-6); close(at.seconds, 435);
  close(atMetres(route, 10000).lat, 10 * KM, 1e-6);
});

test("the next manoeuvre counts down, then the arrival, then nothing", () => {
  const next = nextStep(route, { metres: 3700 });
  assert.equal(next.instruction, "Turn left"); assert.equal(next.away, 300);
  assert.equal(nextStep(route, { metres: 4100 }).instruction, "Arrive");
  assert.equal(nextStep(route, { metres: 10000 }), null);
});

test("passed stops are dropped when the route is worked out again", () => {
  assert.deepEqual(stopsAhead(route, { metres: 5000 }, ["A", "B", "C"]), ["C"]);
  assert.deepEqual(stopsAhead(route, { metres: 1000 }, ["A", "B", "C"]), ["B", "C"]);
});

test("weather ahead is what changes next", () => {
  assert.deepEqual(weatherAhead(route, weather("clear", "rain", "rain"), { seconds: 60 }), { condition: "rain", seconds: 240 });
  assert.deepEqual(weatherAhead(route, weather("rain", "clear", "clear"), { seconds: 60 }), { condition: "rain", clears: true, seconds: 240 });
  assert.equal(weatherAhead(route, weather("clear", "cloudy", "clear"), { seconds: 60 }), null);
});

test("the road is split where its weather turns, with no gaps", () => {
  const parts = stretches(route, weather("clear", "rain", "rain").samples);
  assert.deepEqual(parts.map((p) => p.condition), ["clear", "rain"]);
  assert.deepEqual(parts[0].points.at(-1), parts[1].points[0]);
  assert.deepEqual(parts[1].points.at(-1), route.points.at(-1));
  assert.equal(stretches(route, weather("clear", "rain", "rain").samples, 2)[0].points.length, 3);
});

test("both services' manoeuvre names find an arrow", () => {
  assert.deepEqual(["TURN_LEFT", "turn_slight_right", "ramp_right", "sharp_left", "uturn", "destination", "depart", "roundabout_left"].map(arrow),
    ["turn-left", "slight-right", "slight-right", "turn-left", "uturn", "pin", "straight", "roundabout"]);
});

test("each stop gets the weather met on arrival", () => {
  const route = { stops: [0, 2], samples: [0, 1, 2], seconds: [0, 300, 900] };
  const sample = (condition) => ({ condition, temperature: 20, is_day: true, badge: true });
  const departure = { at: 1000, samples: [sample("clear"), sample("rain"), sample("storm")] };
  assert.deepEqual(stopWeather(route, departure).map((s) => [s.at, s.condition]), [[1000, "clear"], [1900, "storm"]]);
  assert.deepEqual(stopWeather(route, undefined), []);
});

test("only jams and long slow stretches get a marker, named after their road", () => {
  const line = (n) => Array.from({ length: n + 1 }, (_, k) => [48.85 + k * 0.001, 2.35]); // about 111 m apart
  const route = {
    points: line(20), metres: line(20).map((_, k) => k * 111), seconds: line(20).map((_, k) => k * 10), stops: [0, 20],
    steps: [{ index: 0, instruction: "Head north on Rue Lepic" }, { index: 10, instruction: "Turn left onto Avenue Foch toward Étoile" }],
    traffic: [{ speed: "slow", points: line(2) }, { speed: "jam", points: line(20).slice(12, 15) }, { speed: "slow", points: line(20).slice(0, 8) }],
  };
  assert.ok(Math.abs(lineMetres(line(2)) - 222) < 2);
  const found = hazards(route);
  assert.deepEqual(found.map((x) => [x.speed, x.road]), [["jam", "Avenue Foch"], ["slow", "Rue Lepic"]]);
  assert.ok(found[0].lat > 48.862 && found[0].lat < 48.865);
});
