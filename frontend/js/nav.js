// Where you are along a road, and what comes next. Pure functions only.
import { rank } from "./format.js";

const METRES_PER_DEGREE = 111195;
const BEHIND = 200, AHEAD = 3000, CLOSE = 50;

/** Nearest point on segment a-b to p, as { share, offset } with offset in metres. */
function onSegment(p, a, b) {
  const kx = METRES_PER_DEGREE * Math.cos((p[0] * Math.PI) / 180), ky = METRES_PER_DEGREE;
  const bx = (b[1] - a[1]) * kx, by = (b[0] - a[0]) * ky, px = (p[1] - a[1]) * kx, py = (p[0] - a[0]) * ky;
  const length = bx * bx + by * by;
  const share = length ? Math.max(0, Math.min(1, (px * bx + py * by) / length)) : 0;
  return { share, offset: Math.hypot(px - bx * share, py - by * share) };
}

const between = (list, i, share) => list[i] + (list[i + 1] - list[i]) * share;

/**
 * Snap a position to the route. `last` is the previous answer: roads that cross or double back
 * are resolved in favour of the stretch you were already on.
 */
export function locate(route, position, last = null) {
  let best = null, near = null;
  for (let i = 0; i < route.points.length - 1; i++) {
    const { share, offset } = onSegment(position, route.points[i], route.points[i + 1]);
    const metres = between(route.metres, i, share);
    const found = { index: i, share, offset, metres };
    if (!best || offset < best.offset) best = found;
    if (last && metres > last.metres - BEHIND && metres < last.metres + AHEAD && (!near || offset < near.offset)) near = found;
  }
  return at(route, near && near.offset < CLOSE ? near : best);
}

/** The answer for a known distance along the route. */
export function atMetres(route, metres) {
  let i = route.metres.findLastIndex((m) => m <= metres);
  i = Math.max(0, Math.min(i, route.points.length - 2));
  const length = route.metres[i + 1] - route.metres[i];
  return at(route, { index: i, share: length ? Math.min(1, (metres - route.metres[i]) / length) : 0, offset: 0, metres });
}

function at(route, found) {
  const { index: i, share } = found;
  const a = route.points[i], b = route.points[i + 1];
  return {
    ...found,
    seconds: between(route.seconds, i, share),
    lat: a[0] + (b[0] - a[0]) * share,
    lon: a[1] + (b[1] - a[1]) * share,
    heading: bearing(a, b),
  };
}

export function bearing(a, b) {
  const x = (b[1] - a[1]) * Math.cos((a[0] * Math.PI) / 180), y = b[0] - a[0];
  return ((Math.atan2(x, y) * 180) / Math.PI + 360) % 360;
}

/** The next manoeuvre ahead and how far away it is. Null once the last one is behind. */
export function nextStep(route, place) {
  const position = route.steps.findIndex((s) => route.metres[s.index] > place.metres + 5);
  if (position < 0) return null;
  const step = route.steps[position];
  return { ...step, position, away: route.metres[step.index] - place.metres };
}

/** Named stops still ahead, the destination included. */
export const stopsAhead = (route, place, stops) => stops.filter((_, i) => i > 0 && route.metres[route.stops[i]] > place.metres + 30);

/**
 * The next change in the weather on the road ahead, or null.
 * { condition, seconds } to the start of it, or { condition, clears: true, seconds } when leaving it.
 */
export function weatherAhead(route, departure, place) {
  const samples = departure.samples.map((s, i) => ({ ...s, seconds: route.seconds[route.samples[i]] }));
  const here = samples.reduce((a, b) => (Math.abs(b.seconds - place.seconds) < Math.abs(a.seconds - place.seconds) ? b : a));
  const ahead = samples.filter((s) => s.seconds > place.seconds);
  const worse = ahead.find((s) => rank(s.condition) > rank(here.condition));
  if (worse) return { condition: worse.condition, seconds: worse.seconds - place.seconds };
  if (!rank(here.condition)) return null;
  const dry = ahead.find((s) => !rank(s.condition));
  return dry ? { condition: here.condition, clears: true, seconds: dry.seconds - place.seconds } : null;
}

/** The road split where its weather changes, halfway between samples: [{ condition, points }]. */
export function stretches(route, samples, upTo = Infinity) {
  const out = [];
  let from = 0;
  samples.forEach((s, i) => {
    const last = i === samples.length - 1;
    if (!last && samples[i + 1].condition === s.condition) return;
    const here = route.metres[route.samples[i]], next = route.metres[route.samples[i + 1]];
    const end = last ? route.points.length - 1 : route.metres.findIndex((m) => m >= (here + next) / 2);
    const stop = Math.min(end, upTo);
    if (stop > from) out.push({ condition: s.condition, points: route.points.slice(from, stop + 1) });
    from = end;
  });
  return out;
}

/** Which arrow to show for a Google or OSRM manoeuvre name. */
export function arrow(maneuver = "") {
  const m = maneuver.toLowerCase();
  for (const [word, icon] of [["uturn", "uturn"], ["roundabout", "roundabout"], ["destination", "pin"]]) if (m.includes(word)) return icon;
  const side = m.includes("left") ? "left" : m.includes("right") ? "right" : null;
  if (!side) return "straight";
  return m.includes("slight") || /keep|ramp|fork|merge/.test(m) ? `slight-${side}` : `turn-${side}`;
}

/** The weather at each stop on arrival, leaving at `departure`: [{ at, condition, temperature, is_day }]. */
export function stopWeather(route, departure) {
  if (!departure) return [];
  return route.stops.map((index) => {
    const k = route.samples.indexOf(index), met = departure.samples[k];
    return met && { at: departure.at + route.seconds[index], condition: met.condition, temperature: met.temperature, is_day: met.is_day };
  });
}

const HAZARD_SLOW_METRES = 500; // a short slow patch is not worth a marker

/** Length of a line of [lat, lon] points, in metres. */
export function lineMetres(points) {
  let total = 0;
  for (let i = 1; i < points.length; i++) total += onSegment(points[i], points[i - 1], points[i - 1]).offset;
  return total;
}

/** Traffic worth a marker: every jam, and slow stretches long enough to matter. Each is placed
 * halfway along its stretch and named after the road the directions take there. */
export function hazards(route) {
  return (route.traffic ?? []).flatMap((t, i) => {
    const metres = lineMetres(t.points);
    if (t.speed !== "jam" && metres < HAZARD_SLOW_METRES) return [];
    let walked = 0, middle = t.points[0];
    for (let k = 1; k < t.points.length && walked < metres / 2; k++) {
      walked += onSegment(t.points[k], t.points[k - 1], t.points[k - 1]).offset;
      middle = t.points[k];
    }
    const at = locate(route, middle), step = route.steps.findLast((s) => s.index <= at.index);
    const road = step?.instruction.match(/\b(?:onto|on|along|toward)\s+(.+?)(?:\s+toward\b.*)?$/i)?.[1];
    return [{ key: `h${i}`, speed: t.speed, lat: middle[0], lon: middle[1], metres, road }];
  });
}
