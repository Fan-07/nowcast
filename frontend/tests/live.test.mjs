import assert from "node:assert/strict";
import { test } from "node:test";
import { headingOf } from "../js/compass.js";
import { ahead, createLive, motion, turn } from "../js/live.js";
import { vague } from "../js/locate.js";

const M = 1 / 111195; // a metre, in degrees of latitude
const close = (a, b, by, what = "") => assert.ok(Math.abs(a - b) < by, `${what} ${a} is not ${b}`);

/** A clock that only moves when told, and a map that writes down what it is asked. */
function setup() {
  let now = 1000, queue = [];
  const asked = { dots: [], cameras: [] }, look = { lat: 0, lon: 0, zoom: 12, pitch: 0, bearing: 0 };
  const map = {
    me: (spot, facing) => asked.dots.push({ ...spot, facing }),
    aim: (spot, camera) => { asked.cameras.push({ ...spot, ...camera }); Object.assign(look, spot, camera); },
    view: () => ({ ...look }), near: () => true,
  };
  const modes = [];
  const live = createLive({ map: () => map, visible: () => true, onMode: (m) => modes.push(m), clock: () => now, frame: (f) => queue.push(f) });
  const pass = (ms) => { for (let t = 0; t < ms; t += 20) { now += 20; const due = queue; queue = []; due.forEach((f) => f()); } };
  const fix = (metres, more = {}) => live.fix({ lat: metres * M, lon: 0, accuracy: 5, speed: 10, heading: 0, at: now, ...more });
  return { live, asked, modes, look, pass, fix, idle: () => !queue.length };
}

test("the dot glides between fixes without stopping or jumping", () => {
  const { asked, pass, fix, live } = setup();
  for (let s = 0; s < 5; s++) { fix(s * 10); pass(1000); }
  const metres = asked.dots.map((d) => d.lat / M);
  assert.ok(metres.length > 200, "a position for every frame");
  for (let i = 60; i < metres.length; i++) close(metres[i] - metres[i - 1], 0.2, 0.05, "step");
  close(live.spot.lat / M, 50, 1); // where you are now, not where the last fix was
});

test("standing still, the dot stays put and nothing is drawn", () => {
  const { live, pass, fix, idle } = setup();
  fix(0, { speed: 0, accuracy: 10 }); pass(1500);
  fix(4, { speed: 0.1, accuracy: 10 }); pass(1500);
  close(live.spot.lat / M, 0, 0.01);
  assert.ok(idle());
  fix(40, { speed: 0, accuracy: 10 }); pass(1500);
  close(live.spot.lat / M, 40, 0.1);
});

test("speed and course are worked out when the device doesn't say", () => {
  const m = motion({ lat: 0, lon: 0, at: 0 }, { lat: 0, lon: 20 * M, accuracy: 5, speed: null, at: 2000 });
  close(m.speed, 10, 0.1); close(m.course, 90, 0.1);
  assert.deepEqual(motion(null, { lat: 0, lon: 0, accuracy: 5, speed: null, at: 0 }), { speed: 0, course: null });
  close(ahead({ lat: 0, lon: 0 }, 90, 100).lon / M, 100, 0.1);
});

test("turning goes the short way round", () => {
  assert.equal(turn(350, 10), 20); assert.equal(turn(10, 350), -20);
});

test("the map follows you, and a drag lets go of it", () => {
  const { live, look, modes, pass, fix } = setup();
  assert.equal(live.track("follow"), false, "nowhere to go before the first fix");
  fix(0); live.track("follow"); pass(1000); fix(10); pass(1000);
  close(look.lat, live.spot.lat, 1e-9); close(look.zoom, 16, 0.001);
  live.hands(true); pass(100); const before = look.lat; fix(20); pass(500);
  assert.equal(look.lat, before, "no camera moves under a finger");
  live.hands(false, { panned: true });
  assert.deepEqual(modes, ["follow", null]);
});

test("zooming or turning by hand is kept while it follows", () => {
  const { live, look, pass, fix } = setup();
  fix(0); live.track("heading"); pass(1500);
  live.hands(true); Object.assign(look, { zoom: 14, bearing: 70 }); live.hands(false, { panned: true, zoomed: true, turned: true });
  pass(1500);
  assert.equal(live.mode, "follow"); close(look.zoom, 14, 0.001); close(look.bearing, 70, 0.001);
  live.north(); pass(2500);
  close(turn(look.bearing, 0), 0, 0.5);
});

test("the map turns with the phone's compass, and with your course once you move", () => {
  const { live, look, pass, fix } = setup();
  fix(0, { speed: 0, heading: null }); live.compass(120); live.track("heading"); pass(2500);
  close(look.bearing, 120, 0.5);
  for (let s = 1; s < 4; s++) { fix(s * 10, { heading: 0 }); pass(1000); }
  close(turn(look.bearing, 0), 0, 0.5);
});

const road = { points: [[0, 0], [100 * M, 0], [100 * M, 100 * M]], metres: [0, 100, 200], seconds: [0, 10, 20] };
const on = (metres) => ({ metres });

test("on a route the dot goes round the corner, never across it or backwards", () => {
  const { live, asked, look, pass, fix } = setup();
  for (let s = 0; s < 15; s++) { fix(0); live.drive(road, on(s * 10 + (s % 2 ? 4 : -4))); if (!s) live.track("drive"); pass(1000); }
  for (const d of asked.dots) assert.ok(Math.abs(d.lon) < 1e-9 || Math.abs(d.lat - 100 * M) < 1e-9, "on the road");
  const gone = asked.dots.map((d) => (d.lat + d.lon) / M);
  for (let i = 1; i < gone.length; i++) assert.ok(gone[i] >= gone[i - 1] - 1e-6, "forwards");
  close(look.bearing, 90, 1);
  live.free(); assert.equal(live.mode, null);
});

test("the compass is read flat, upright and sideways", () => {
  close(headingOf({ alpha: 90, beta: 0, gamma: 0 }), 270, 0.01);
  close(headingOf({ alpha: 90, beta: 80, gamma: 0 }), 270, 0.01);
  close(headingOf({ alpha: 90, beta: 0, gamma: 0 }, 90), 0.0, 0.01);
});

test("a vague network position right after a good one is ignored", () => {
  const good = { accuracy: 8, at: 0 };
  assert.ok(vague(good, { accuracy: 900, at: 3000 }));
  assert.ok(!vague(good, { accuracy: 900, at: 30000 }) && !vague(good, { accuracy: 30, at: 1000 }) && !vague(null, { accuracy: 900, at: 0 }));
});
