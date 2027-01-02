// One map, two engines. Both return the same functions:
//   badges(list)            [{ key, lat, lon, el, below }] labels pinned to places; same key and el = left alone
//   road(parts)             [{ condition, points }] the weather-coloured route; [] for none
//   ghosts(lines)           [points] the other ways of travelling, faint and dashed
//   traffic(stretches)      [{ speed: "slow" | "jam", points }] slow parts of the route, drawn over it
//   rain({ road, spots, at }) rain imagery, cut out around the route and the given points only
//   radar(frame)            where it is raining right now, over the whole map; { tiles: "" } hides it
//   me({lat,lon}, facing)   moves the label with key "me", and points it that way (null: unknown)
//   aim(point, { zoom, pitch, bearing, down }) puts the camera there at once, for one frame
//   view() the camera now, near(point, down) is it about where aim would put it, north() turns back
//   jump(point, zoom) fit(points) fly(point, zoom) follow(point, heading) release() center() resize()
// handlers: onTap({lat,lon}), onMove({lat,lon}) after the user moves the map, onTurn(bearing)
//   as it rotates, onHands(true) and onHands(false, { panned, zoomed, turned }) around a gesture, padding() -> edges covered by panels
import { readPalette } from "./palette.js";

export async function createMap(box, config, handlers) {
  const engine = await (config.map === "google" ? import("./google.js") : import("./open.js"));
  return engine.createMap(box, { ...config, palette: readPalette(), ...handlers });
}
