// One map, two engines. Both return the same functions:
//   badges(list)            [{ key, lat, lon, el, below }] labels pinned to places; same key and el = left alone
//   road(parts)             [{ condition, points }] the weather-coloured route; [] for none
//   ghosts(lines)           [points] the other ways of travelling, faint and dashed
//   traffic(stretches)      [{ speed: "slow" | "jam", points }] slow parts of the route, drawn over it
//   rain({ road, spots, at }) rain imagery, cut out around the route and the given points only
//   radar(frame)            where it is raining right now, over the whole map; { tiles: "" } hides it
//   jump(point, zoom) fit(points) fly(point, zoom) follow(point, heading) release() center() resize()
// handlers: onTap({lat,lon}), onMove({lat,lon}) after the user moves the map, padding() -> edges covered by panels
import { readPalette } from "./palette.js";

export async function createMap(box, config, handlers) {
  const engine = await (config.map === "google" ? import("./google.js") : import("./open.js"));
  return engine.createMap(box, { ...config, palette: readPalette(), ...handlers });
}
