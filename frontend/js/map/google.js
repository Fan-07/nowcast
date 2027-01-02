// Google Maps, styled to match the open engine. Labels are positioned here, since Google's own
// markers cannot be combined with a custom monochrome style.
import { api } from "../api.js";
import { paintRain } from "./rain-tile.js";

const LABEL_ROOM = 44; // so labels at the ends of a route are not cut off
const toLatLng = ({ lat, lon }) => ({ lat, lng: lon });

const monochrome = (p) => [
  { elementType: "geometry", stylers: [{ color: p.land }] },
  { elementType: "labels.icon", stylers: [{ visibility: "off" }] },
  { elementType: "labels.text.fill", stylers: [{ color: p.label }] },
  { elementType: "labels.text.stroke", stylers: [{ color: p.land }] },
  { featureType: "poi", stylers: [{ visibility: "off" }] },
  { featureType: "transit", stylers: [{ visibility: "off" }] },
  { featureType: "landscape.man_made", elementType: "geometry", stylers: [{ color: p.building }] },
  { featureType: "landscape.natural", elementType: "geometry", stylers: [{ color: p.land }] },
  { featureType: "road", elementType: "geometry.fill", stylers: [{ color: p.road }] },
  { featureType: "road", elementType: "geometry.stroke", stylers: [{ visibility: "off" }] },
  { featureType: "road.highway", elementType: "geometry.fill", stylers: [{ color: p.highway }] },
  { featureType: "water", elementType: "geometry", stylers: [{ color: p.water }] },
  { featureType: "administrative.country", elementType: "geometry.stroke", stylers: [{ color: p.border }] },
  { featureType: "administrative.locality", elementType: "labels.text.fill", stylers: [{ color: p.labelStrong }] },
];

function load(key) {
  return new Promise((done, fail) => {
    window.nowcastMapReady = done;
    const query = new URLSearchParams({ ...(key && { key }), v: "weekly", loading: "async", callback: "nowcastMapReady" });
    const script = Object.assign(document.createElement("script"), { src: `https://maps.googleapis.com/maps/api/js?${query}`, async: true });
    script.onerror = () => fail(new Error("The map couldn't load. Check your connection, then reload."));
    document.head.append(script);
  });
}

export async function createMap(box, { key, palette, onTap, onMove, onHands, padding }) {
  await load(key);
  const { Map: GoogleMap, OverlayView, Polyline, RenderingType } = await google.maps.importLibrary("maps");
  const canvas = document.createElement("div"); // Google repositions the box it is given
  canvas.className = "map__canvas";
  box.replaceChildren(canvas);
  const map = new GoogleMap(canvas, {
    center: { lat: 25, lng: 0 }, zoom: 3, colorScheme: "DARK", styles: monochrome(palette), backgroundColor: palette.land,
    disableDefaultUI: true, clickableIcons: false, gestureHandling: "greedy", renderingType: RenderingType.RASTER,
  });
  /** How far the middle of the uncovered part of the map is from the middle of all of it. */
  const offset = (down = 0) => { const p = padding(); return [(p.left - p.right) / 2, (p.top - p.bottom) / 2 + down * (box.clientHeight - p.top - p.bottom)]; };
  const shifted = (point, sign, down) => {
    const flat = map.getProjection(), at = flat.fromLatLngToPoint(point), [x, y] = offset(down), scale = 2 ** map.getZoom();
    return flat.fromPointToLatLng(new google.maps.Point(at.x + (sign * x) / scale, at.y + (sign * y) / scale));
  };
  await new Promise((done) => (map.getProjection() ? done() : google.maps.event.addListenerOnce(map, "projection_changed", done)));
  const center = () => { const c = shifted(map.getCenter(), 1); return { lat: c.lat(), lon: c.lng() }; };
  const aim = (point) => map.panTo(shifted(new google.maps.LatLng(toLatLng(point)), -1));
  map.addListener("click", (e) => onTap({ lat: e.latLng.lat(), lon: e.latLng.lng() }));
  map.addListener("dragstart", () => onHands(true));
  map.addListener("dragend", () => onHands(false, { panned: true }));
  map.addListener("dragend", () => google.maps.event.addListenerOnce(map, "idle", () => onMove(center())));

  class Badge extends OverlayView {
    constructor(b) { super(); Object.assign(this, b); this.holder = document.createElement("div"); this.holder.className = "map-anchor"; this.holder.append(b.el); }
    onAdd() { OverlayView.preventMapHitsFrom(this.holder); this.getPanes().overlayMouseTarget.append(this.holder); }
    draw() {
      const at = this.getProjection().fromLatLngToDivPixel(toLatLng(this));
      this.holder.style.translate = `${at.x}px ${at.y}px`; // position only; the look is in badge.css
    }
    onRemove() { this.holder.remove(); }
  }

  const shown = new Map();
  let lines = [], ghostLines = [], trafficLines = [], rain = null;
  const path = (points) => points.map(([lat, lng]) => ({ lat, lng }));
  return {
    center,
    resize() {},
    // Google only turns and tilts maps styled in its cloud console, so this one stays north up.
    me(point) {
      const dot = shown.get("me");
      if (dot) { Object.assign(dot, { lat: point.lat, lon: point.lon }); if (dot.getProjection()) dot.draw(); }
    },
    view: () => ({ ...center(), zoom: map.getZoom(), pitch: 0, bearing: 0 }),
    aim(point, { zoom, down }) {
      if (Math.round(zoom) !== map.getZoom()) map.setZoom(Math.round(zoom));
      map.setCenter(shifted(new google.maps.LatLng(toLatLng(point)), -1, down));
    },
    near: () => false,
    north() {},
    badges(list) {
      const keep = new Set(list.map((b) => b.key));
      for (const [id, b] of shown) if (!keep.has(id)) { b.setMap(null); shown.delete(id); }
      for (const b of list) {
        const old = shown.get(b.key);
        if (old?.el === b.el) { Object.assign(old, { lat: b.lat, lon: b.lon }); if (old.getProjection()) old.draw(); continue; }
        old?.setMap(null);
        const badge = new Badge(b);
        badge.setMap(map);
        shown.set(b.key, badge);
      }
    },
    road(parts) {
      lines.forEach((l) => l.setMap(null));
      lines = parts.flatMap(({ condition, points }) => {
        const path = points.map(([lat, lng]) => ({ lat, lng })), strokeColor = palette.weather(condition);
        const draw = (options) => new Polyline({ map, path, strokeColor, clickable: false, ...options });
        return [
          draw({ strokeWeight: 22, strokeOpacity: 0.12, zIndex: 1 }), draw({ strokeWeight: 14, strokeOpacity: 0.2, zIndex: 1 }),
          draw({ strokeWeight: 9, strokeColor: palette.land, zIndex: 2 }), draw({ strokeWeight: 5, zIndex: 3 }),
        ];
      });
    },
    ghosts(list) {
      ghostLines.forEach((l) => l.setMap(null));
      const dash = { path: "M 0,-1 0,1", strokeOpacity: 0.6, strokeColor: palette.ghost, scale: 3 };
      ghostLines = list.map((points) => new Polyline({ map, path: path(points), strokeOpacity: 0, clickable: false, zIndex: 0, icons: [{ icon: dash, offset: "0", repeat: "12px" }] }));
    },
    traffic(stretches) {
      trafficLines.forEach((l) => l.setMap(null));
      trafficLines = stretches.map((t) => new Polyline({ map, path: path(t.points), strokeColor: palette.traffic[t.speed], strokeWeight: 3, clickable: false, zIndex: 4 }));
    },
    radar() {}, // Google has its own rain imagery, along the route
    rain(mask) {
      map.overlayMapTypes.clear();
      rain = mask && {
        tileSize: new google.maps.Size(256, 256), maxZoom: 16,
        getTile(tile, zoom, doc) {
          const canvas = Object.assign(doc.createElement("canvas"), { width: 256, height: 256 });
          const across = 2 ** zoom, x = ((tile.x % across) + across) % across;
          if (tile.y >= 0 && tile.y < across) paintRain(canvas, { x, y: tile.y, zoom }, mask, api.rainTile(zoom, x, tile.y, mask.at));
          return canvas;
        },
        releaseTile() {},
      };
      if (rain) map.overlayMapTypes.push(rain);
    },
    fit(points) {
      const bounds = new google.maps.LatLngBounds();
      for (const [lat, lng] of points) bounds.extend({ lat, lng });
      map.fitBounds(bounds, Object.fromEntries(Object.entries(padding()).map(([side, px]) => [side, px + LABEL_ROOM])));
      google.maps.event.addListenerOnce(map, "idle", () => map.getZoom() > 14 && map.setZoom(14));
    },
    jump(point, zoom) { map.setZoom(zoom); map.setCenter(shifted(new google.maps.LatLng(toLatLng(point)), -1)); },
    fly(point, zoom) { map.setZoom(zoom ?? Math.max(map.getZoom(), 12)); aim(point); },
    follow(point) { if (map.getZoom() < 16) map.setZoom(16); aim(point); },
    release() {},
  };
}
