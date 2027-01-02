// Your dot between fixes. A phone gives a position about once a second; this keeps the dot, the way
// it points and the map that follows it moving smoothly in between, on every frame.
import { atMetres, bearing, lineMetres } from "./nav.js";

const GAP_MS = 1000, MIN_GAP_MS = 200, MAX_GAP_MS = 2500; // between two fixes
const MOVING = 0.7; // m/s: slower than this, the speed and course of a fix are noise
const STILL_METRES = 4; // standing still, a fix wanders about this much
const STALE_MS = 3000; // after this long without a fix, you have stopped
const FAR_METRES = 300; // further than this the dot jumps instead of gliding
const BACK_METRES = 30; // on a route, a fix this little behind is noise too
const ENTER_MS = 700, TURN_MS = 200, SETTLED_DEGREES = 0.3;
const METRES_PER_DEGREE = 111195;
/** How the map follows you: north up (or however you turned it), the way you face, or on a route. */
export const CAMERAS = { follow: { zoom: 16, pitch: 0, down: 0 }, heading: { zoom: 17, pitch: 45, down: 0.2 }, drive: { zoom: 16.5, pitch: 50, down: 0.2 } };

const clamp = (v, low, high) => Math.max(low, Math.min(high, v));
const mix = (a, b, share) => a + (b - a) * share;
const metresBetween = (a, b) => lineMetres([[a.lat, a.lon], [b.lat, b.lon]]);
/** From one bearing to another the short way round, -180 to 180. */
export const turn = (from, to) => ((to - from) % 360 + 540) % 360 - 180;
const swing = (from, to, share) => (from + turn(from, to) * share + 360) % 360;

/** Speed in m/s and course in degrees (null when unknown or standing still). */
export function motion(last, fix) {
  if (fix.speed != null) {
    if (!(fix.speed > MOVING)) return { speed: 0, course: null };
    return { speed: fix.speed, course: Number.isFinite(fix.heading) ? fix.heading : null };
  }
  const metres = last ? metresBetween(last, fix) : 0, seconds = last ? (fix.at - last.at) / 1000 : 0;
  if (!(seconds > 0) || metres < Math.max(STILL_METRES, fix.accuracy / 2) || metres / seconds < MOVING) return { speed: 0, course: null };
  return { speed: metres > FAR_METRES ? 0 : metres / seconds, course: bearing([last.lat, last.lon], [fix.lat, fix.lon]) };
}

/** The point `metres` from here, going `course`. */
export function ahead({ lat, lon }, course, metres) {
  if (course == null || !metres) return { lat, lon };
  const angle = (course * Math.PI) / 180;
  return { lat: lat + (metres * Math.cos(angle)) / METRES_PER_DEGREE, lon: lon + (metres * Math.sin(angle)) / (METRES_PER_DEGREE * Math.cos((lat * Math.PI) / 180)) };
}

/**
 * map() gives the map once there is one; visible() says if it is on screen. onMode(mode) runs when
 * the map starts or stops following: "follow", "heading", "drive" or null.
 */
export function createLive({ map, visible, onMode, calm = () => false, clock = () => performance.now(), frame = (run) => requestAnimationFrame(run) }) {
  let last = null, held = null, moved = { speed: 0, course: null }, gap = GAP_MS, fixedAt = 0; // the fixes
  let spot = null, glide = null, road = null, along = 0, previewing = false; // the dot
  let compass = null, course = null, facing = null; // which way it points
  let mode = null, camera = null, hands = false, running = false, before = 0; // the map

  const going = () => moved.speed > 0 && clock() - fixedAt < STALE_MS;
  const wanted = () => (road ? course : going() ? course : compass ?? course);

  function run() {
    if (running) return;
    running = true;
    frame(tick);
  }
  function tick() {
    running = false;
    const now = clock(), step = before ? Math.min(now - before, 100) : 16;
    before = now;
    if (!map() || previewing || !spot) { before = 0; return; }
    const still = calm() || !visible();
    let busy = false;
    if (glide) {
      const share = still ? 1 : clamp((now - glide.start) / glide.ms, 0, 1);
      if (road) {
        along = mix(glide.from, glide.to, share);
        const at = atMetres(road, along);
        spot = { lat: at.lat, lon: at.lon };
        course = at.heading;
      } else spot = { lat: mix(glide.from.lat, glide.to.lat, share), lon: mix(glide.from.lon, glide.to.lon, share) };
      if (share < 1) busy = true; else glide = null;
    }
    const soften = still ? 1 : 1 - Math.exp(-step / TURN_MS);
    const target = wanted();
    if (target != null) {
      facing = facing == null ? target : swing(facing, target, soften);
      if (Math.abs(turn(facing, target)) > SETTLED_DEGREES) busy = true;
    }
    if (visible()) {
      map().me(spot, facing);
      if (mode && !hands) busy = steer(now, still, soften) || busy;
    }
    if (busy) run(); else before = 0;
  }
  function steer(now, still, soften) {
    const look = CAMERAS[mode], share = still ? 1 : clamp((now - camera.start) / ENTER_MS, 0, 1), eased = 1 - (1 - share) ** 3;
    const { from } = camera, to = camera.hold ?? facing ?? camera.bearing;
    camera.bearing = swing(camera.bearing, to, soften);
    map().aim({ lat: mix(from.lat, spot.lat, eased), lon: mix(from.lon, spot.lon, eased) }, {
      zoom: mix(from.zoom, camera.zoom, eased), pitch: mix(from.pitch, camera.pitch, eased), bearing: camera.bearing, down: look.down * eased,
    });
    return share < 1 || Math.abs(turn(camera.bearing, to)) > SETTLED_DEGREES;
  }
  function enter(next, look) {
    const from = map().view();
    camera = { ...look, from, bearing: from.bearing, start: clock() };
    const changed = mode !== next;
    mode = next;
    if (changed) onMode(mode);
    run();
  }
  function stop() {
    if (!mode) return;
    mode = null;
    onMode(null);
  }

  return {
    get mode() { return mode; },
    /** Where the dot is right now; null while stepping through a route. */
    get spot() { return previewing ? null : spot; },
    get facing() { return wanted(); },

    fix(position) {
      const first = !last;
      if (last) gap = clamp(position.at - last.at, MIN_GAP_MS, MAX_GAP_MS);
      moved = motion(last, position);
      last = position;
      fixedAt = clock();
      if (road || previewing) return;
      // standing still: stay put unless this fix is clearly elsewhere or clearly better
      if (!first && !moved.speed && metresBetween(held, position) < Math.max(STILL_METRES, position.accuracy / 2) && position.accuracy > held.accuracy * 0.7) return run();
      held = position;
      course = moved.course ?? course;
      const to = ahead(position, moved.course, (moved.speed * gap) / 1000);
      if (!spot || metresBetween(spot, to) > FAR_METRES) spot = to;
      glide = { from: spot, to, start: clock(), ms: gap };
      run();
    },
    compass(degrees) {
      compass = degrees;
      if (!going() && !road && Math.abs(turn(facing ?? degrees + 180, degrees)) > 1) run();
    },

    /** On a route: the dot keeps to the road, from where it is to where you will be by the next fix. */
    drive(route, place) {
      const same = road === route && !previewing;
      const to = Math.min(route.metres.at(-1), place.metres + (moved.speed * gap) / 1000);
      let from = same && Math.abs(to - along) < FAR_METRES ? along : place.metres;
      road = route;
      previewing = false;
      glide = { from, to: to < from && from - to < BACK_METRES ? from : to, start: clock(), ms: gap };
      if (!same) {
        along = from;
        const at = atMetres(route, along);
        spot = { lat: at.lat, lon: at.lon };
        course = at.heading;
      }
      run();
    },
    /** Stepping through the route: the dot is wherever the step is, so leave it alone. */
    preview() { stop(); previewing = true; road = glide = null; },
    /** Off the route again: back to where the last fix was. */
    free() {
      stop();
      previewing = false;
      road = glide = null;
      if (!last) return;
      held = last;
      spot = { lat: last.lat, lon: last.lon };
      run();
    },

    /** Keep the map on you from now on. */
    track(next, look = {}) {
      if (!spot || previewing || !map()) return false;
      hands = false;
      const { zoom, pitch } = CAMERAS[next], now = map().view();
      enter(next, { zoom: next === "follow" ? Math.max(zoom, now.zoom) : zoom, pitch, hold: next === "follow" ? now.bearing : null, ...look });
      return true;
    },
    stop,
    /** The map is being moved by hand, so stay out of its way; `did` says how, once let go. */
    hands(on, did = {}) {
      hands = on;
      if (on || !mode) return;
      const adjusted = did.zoomed || did.turned;
      if (did.panned && !(adjusted && map().near(spot, CAMERAS[mode].down))) return stop();
      if (did.turned && mode === "drive") return stop();
      if (!adjusted) return run();
      const now = map().view();
      enter(did.turned ? "follow" : mode, { zoom: now.zoom, pitch: now.pitch, hold: did.turned || mode === "follow" ? now.bearing : null });
    },
    north() {
      if (!mode || mode === "drive") return false;
      const now = map().view();
      enter("follow", { zoom: now.zoom, pitch: 0, hold: 0 });
      return true;
    },
  };
}
