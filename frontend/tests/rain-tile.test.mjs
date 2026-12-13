import assert from "node:assert/strict";
import { test } from "node:test";
import { inTile, touches } from "../js/map/rain-tile.js";

test("coordinates land on the right pixel", () => {
  assert.deepEqual(inTile([0, 0], { x: 0, y: 0, zoom: 0 }), [128, 128]);
  const [x, y] = inTile([48.8566, 2.3522], { x: 518, y: 352, zoom: 10 }); // the tile that holds Paris
  assert.ok(x > 0 && x < 256 && y > 0 && y < 256);
});

test("only tiles the route or a place reaches are asked for", () => {
  const mask = { road: [[48.8566, 2.3522], [48.9, 3.5]], spots: [] };
  assert.ok(touches({ x: 518, y: 352, zoom: 10 }, mask));
  assert.ok(touches({ x: 520, y: 351, zoom: 10 }, mask)); // crossed between two far-apart points
  assert.ok(!touches({ x: 518, y: 355, zoom: 10 }, mask));
  assert.ok(touches({ x: 518, y: 352, zoom: 10 }, { road: [], spots: [[48.8566, 2.3522]] }));
});
