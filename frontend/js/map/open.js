// MapLibre with OpenFreeMap's vector tiles: free, no key.
import * as maplibre from "../../vendor/maplibre/maplibre-gl.mjs";
import { openStyle } from "./open-style.js";

const LABEL_ROOM = 44; // so labels at the ends of a route are not cut off
const RADAR_OPACITY = 0.55; // the roads and the route stay readable through it
const toLngLat = ({ lat, lon }) => [lon, lat];
const zoomed = (far, near) => ["interpolate", ["linear"], ["zoom"], 8, far, 13, near];
const line = ({ condition, points }, color) => ({
  type: "Feature", properties: { color: color(condition) },
  geometry: { type: "LineString", coordinates: points.map(([lat, lon]) => [lon, lat]) },
});

export async function createMap(box, { palette, onTap, onMove, padding }) {
  const map = new maplibre.Map({
    container: box, style: openStyle(palette), center: [0, 25], zoom: 1.6, maxPitch: 60,
    attributionControl: false, dragRotate: false, pitchWithRotate: false,
  });
  map.addControl(new maplibre.AttributionControl({ compact: true }), "top-right");
  map.touchZoomRotate.disableRotation();
  await new Promise((done) => map.once("style.load", done));
  map.once("idle", () => { // the credits stay one click away, behind their "i"
    const credits = box.querySelector(".maplibregl-ctrl-attrib");
    credits?.classList.remove("maplibregl-compact-show");
    credits?.removeAttribute("open");
  });

  const under = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
  const empty = { type: "FeatureCollection", features: [] };
  for (const source of ["ghosts", "route", "traffic"]) map.addSource(source, { type: "geojson", data: empty });
  const layer = (id, paint, source = "route") => map.addLayer({ id, type: "line", source, layout: { "line-cap": "round", "line-join": "round" }, paint }, under);
  layer("ghost-line", { "line-color": palette.ghost, "line-width": 4, "line-opacity": 0.55, "line-dasharray": [1, 1.6] }, "ghosts");
  layer("route-glow", { "line-color": ["get", "color"], "line-width": zoomed(6, 22), "line-blur": zoomed(4, 18), "line-opacity": 0.55 });
  layer("route-edge", { "line-color": palette.land, "line-width": 9 });
  layer("route-line", { "line-color": ["get", "color"], "line-width": 5 });
  layer("traffic-line", { "line-color": ["get", "color"], "line-width": 3 }, "traffic");

  map.on("click", (e) => onTap({ lat: e.lngLat.lat, lon: e.lngLat.wrap().lng }));
  map.on("moveend", (e) => e.originalEvent && onMove(center()));
  /** How far the middle of the uncovered part of the map is from the middle of all of it. */
  const offset = (down = 0) => { const p = padding(); return [(p.left - p.right) / 2, (p.top - p.bottom) / 2 + down * (box.clientHeight - p.top - p.bottom)]; };
  const center = () => {
    const [x, y] = offset(), c = map.unproject([box.clientWidth / 2 + x, box.clientHeight / 2 + y]).wrap();
    return { lat: c.lat, lon: c.lng };
  };

  const shown = new Map();
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const still = { bearing: 0, pitch: 0 };
  return {
    center,
    resize: () => map.resize(),
    badges(list) {
      const keep = new Set(list.map((b) => b.key));
      for (const [key, b] of shown) if (!keep.has(key)) { b.marker.remove(); shown.delete(key); }
      for (const b of list) {
        const old = shown.get(b.key);
        if (old?.el === b.el) { old.marker.setLngLat(toLngLat(b)); continue; }
        old?.marker.remove();
        shown.set(b.key, { el: b.el, marker: new maplibre.Marker({ element: b.el, anchor: b.below ? "top" : "center" }).setLngLat(toLngLat(b)).addTo(map) });
      }
    },
    road: (parts) => map.getSource("route").setData({ type: "FeatureCollection", features: parts.map((p) => line(p, palette.weather)) }),
    ghosts: (lines) => map.getSource("ghosts").setData({ type: "FeatureCollection", features: lines.map((points) => line({ points }, () => palette.ghost)) }),
    traffic: (stretches) => map.getSource("traffic").setData({ type: "FeatureCollection", features: stretches.map((t) => line({ condition: t.speed, points: t.points }, (speed) => palette.traffic[speed])) }),
    rain() {}, // imagery needs a Google key
    radar(frame) {
      const source = map.getSource("radar");
      if (!frame.tiles) { if (source) { map.removeLayer("radar"); map.removeSource("radar"); } return; }
      if (source) { source.setTiles([frame.tiles]); return; }
      map.addSource("radar", { type: "raster", tiles: [frame.tiles], tileSize: 256, maxzoom: frame.max_zoom, attribution: frame.credit });
      map.addLayer({ id: "radar", type: "raster", source: "radar", paint: { "raster-opacity": RADAR_OPACITY, "raster-fade-duration": 0 } }, "ghost-line");
    },
    fit(points) {
      const bounds = new maplibre.LngLatBounds();
      for (const [lat, lon] of points) bounds.extend([lon, lat]);
      const edge = Object.fromEntries(Object.entries(padding()).map(([side, px]) => [side, px + LABEL_ROOM]));
      map.fitBounds(bounds, { ...still, padding: edge, maxZoom: 14, duration: calm() ? 0 : 900 });
    },
    jump: (point, zoom) => map.easeTo({ center: toLngLat(point), zoom, offset: offset(), duration: 0 }),
    fly: (point, zoom) => map.easeTo({ ...still, center: toLngLat(point), zoom: zoom ?? Math.max(map.getZoom(), 12), offset: offset(), duration: calm() ? 0 : 700 }),
    follow: (point, heading) => map.easeTo({ center: toLngLat(point), zoom: 16.5, pitch: 50, bearing: heading, offset: offset(0.2), duration: calm() ? 0 : 900 }),
    release: () => map.easeTo({ ...still, duration: calm() ? 0 : 500 }),
  };
}
