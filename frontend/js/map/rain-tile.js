// Cuts rain imagery down to the road being travelled and the places being watched.
const TILE = 256, ROAD_WIDTH = 64, SPOT_RADIUS = 44;

/** Latitude and longitude to pixels inside one map tile (Web Mercator). */
export function inTile([lat, lon], { x, y, zoom }) {
  const size = TILE * 2 ** zoom, sin = Math.sin((lat * Math.PI) / 180);
  return [((lon + 180) / 360) * size - x * TILE, (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size - y * TILE];
}

const reaches = ([x, y], margin) => x > -margin && y > -margin && x < TILE + margin && y < TILE + margin;

/** True when any part of the mask falls on this tile, so other tiles are never requested. */
export function touches(tile, { road, spots }) {
  if (spots.some((p) => reaches(inTile(p, tile), SPOT_RADIUS))) return true;
  const points = road.map((p) => inTile(p, tile)), margin = ROAD_WIDTH / 2;
  return points.some((b, i) => {
    const a = points[i - 1] ?? b;
    return Math.max(a[0], b[0]) > -margin && Math.min(a[0], b[0]) < TILE + margin && Math.max(a[1], b[1]) > -margin && Math.min(a[1], b[1]) < TILE + margin;
  });
}

export function paintRain(canvas, tile, mask, url) {
  if (!touches(tile, mask)) return;
  const image = new Image();
  image.onload = () => {
    const c = canvas.getContext("2d");
    c.filter = "blur(8px)";
    c.lineWidth = ROAD_WIDTH; c.lineCap = c.lineJoin = "round";
    c.beginPath();
    mask.road.forEach((p, i) => c[i ? "lineTo" : "moveTo"](...inTile(p, tile)));
    c.stroke();
    for (const p of mask.spots) { c.beginPath(); c.arc(...inTile(p, tile), SPOT_RADIUS, 0, 2 * Math.PI); c.fill(); }
    c.filter = "none";
    c.globalCompositeOperation = "source-in";
    c.drawImage(image, 0, 0, TILE, TILE);
  };
  image.src = url;
}
