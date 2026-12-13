// The monochrome map: land, water, roads and names. Nothing else is drawn.
const kinds = (...names) => ["match", ["get", "class"], names, true, false];
const grow = (...stops) => ["interpolate", ["exponential", 1.5], ["zoom"], ...stops];
const name = ["coalesce", ["get", "name:en"], ["get", "name:latin"], ["get", "name"]];

export function openStyle(p) {
  const fill = (id, source, color, extra = {}) => ({ id, type: "fill", source: "map", "source-layer": source, paint: { "fill-color": color }, ...extra });
  const road = (id, filter, color, width, minzoom = 0) => ({
    id, type: "line", source: "map", "source-layer": "transportation", filter, minzoom,
    layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": color, "line-width": width },
  });
  const label = (id, source, filter, size, color, extra = {}) => ({
    id, type: "symbol", source: "map", "source-layer": source, ...(filter && { filter }), ...extra,
    layout: { "text-field": name, "text-font": ["Noto Sans Regular"], "text-size": size, "text-max-width": 8, ...extra.layout },
    paint: { "text-color": color, "text-halo-color": p.land, "text-halo-width": 1.5 },
  });
  return {
    version: 8,
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: { map: { type: "vector", url: "https://tiles.openfreemap.org/planet" } },
    layers: [
      { id: "land", type: "background", paint: { "background-color": p.land } },
      fill("park", "landcover", p.park, { filter: kinds("wood", "grass") }),
      fill("water", "water", p.water),
      { id: "river", type: "line", source: "map", "source-layer": "waterway", paint: { "line-color": p.water, "line-width": grow(8, 0.5, 16, 4) } },
      fill("building", "building", p.building, { minzoom: 14 }),
      road("path", kinds("service", "track", "path"), p.building, grow(14, 0.5, 18, 4), 14),
      road("street", kinds("minor", "tertiary"), p.road, grow(11, 0.4, 14, 1.6, 18, 12), 11),
      road("main", kinds("primary", "secondary", "trunk"), p.road, grow(6, 0.4, 12, 1.8, 18, 18), 6),
      road("highway", kinds("motorway"), p.highway, grow(5, 0.5, 12, 2.4, 18, 22), 5),
      { id: "border", type: "line", source: "map", "source-layer": "boundary", filter: ["==", ["get", "admin_level"], 2], paint: { "line-color": p.border, "line-width": 0.8 } },
      label("street-name", "transportation_name", null, 10, p.label, { minzoom: 14, layout: { "symbol-placement": "line" } }),
      label("area", "place", kinds("suburb", "neighbourhood", "village", "hamlet"), 11, p.label, { minzoom: 11 }),
      label("town", "place", kinds("town"), 12, p.label, { minzoom: 8 }),
      label("city", "place", kinds("city"), ["interpolate", ["linear"], ["zoom"], 4, 11, 10, 16], p.labelStrong, { minzoom: 4 }),
      label("country", "place", kinds("country"), 12, p.label, { maxzoom: 6 }),
    ],
  };
}
