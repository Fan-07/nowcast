// Keeps the app's own files so it opens with no signal and installs to the home screen.
// Always asks the network first, so a newer version shows as soon as there is one.
// Weather (anything under /api) never comes from here: the page keeps its own last copy and
// says how old it is. The map does: tiles seen or kept for a trip carry on working offline.
const SHELL = "nowcast-shell", MAP = "nowcast-map";
const MAP_HOST = "tiles.openfreemap.org";
const MAP_ENTRIES = 2500; // about 50 MB at most; the oldest go first
const TRIP_TILES = 900; // most a trip may keep, closest zoom first
const TRIP_ZOOMS = [14, 13, 12, 11, 10, 9, 8];

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

// An alert sent by the server while the app is closed. Same tag as the page uses, so it shows once.
self.addEventListener("push", (event) => {
  const alert = event.data?.json() ?? {};
  event.waitUntil(self.registration.showNotification(alert.title ?? "Nowcast", {
    body: alert.body, tag: alert.tag, requireInteraction: Boolean(alert.urgent), icon: "icons/icon-192.png", badge: "icons/icon-192.png",
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(self.clients.matchAll({ type: "window" }).then((open) => (open[0] ? open[0].focus() : self.clients.openWindow("./"))));
});

/** Network first; a good answer is kept, and the kept one is used when there is no network. */
async function fresh(request, name, fallback) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const copy = response.clone();
      caches.open(name).then((cache) => cache.put(request, copy));
    }
    return response;
  } catch (e) {
    return (await caches.match(request, { ignoreSearch: request.mode === "navigate" })) ?? (fallback ? fallback() : Promise.reject(e));
  }
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET") return;
  if (url.hostname === MAP_HOST) return event.respondWith(fresh(event.request, MAP));
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  event.respondWith(fresh(event.request, SHELL, () => caches.match("./", { ignoreSearch: true })));
});

// --- keeping the map along a trip ---

const tile = (lat, lon, z) => {
  const n = 2 ** z, rad = (lat * Math.PI) / 180;
  return [((lon + 180) / 360) * n, ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * n];
};

/** Every tile the road passes through, nearest zoom first, with the next one over where the
 * road runs close to an edge (the map shows a little either side of you). */
function tilesAlong(points) {
  const out = new Set();
  for (const z of TRIP_ZOOMS) {
    for (let i = 0; i < points.length; i++) {
      const [x, y] = tile(...points[i], z);
      const [nx, ny] = i + 1 < points.length ? tile(...points[i + 1], z) : [x, y];
      const steps = Math.max(1, Math.ceil(Math.hypot(nx - x, ny - y) * 4)); // never skip a tile
      for (let s = 0; s < steps; s++) {
        const px = x + ((nx - x) * s) / steps, py = y + ((ny - y) * s) / steps;
        const fx = px % 1, fy = py % 1;
        for (const dx of [fx < 0.25 ? -1 : 0, 0, fx > 0.75 ? 1 : 0]) {
          for (const dy of [fy < 0.25 ? -1 : 0, 0, fy > 0.75 ? 1 : 0]) out.add(`${z}/${Math.floor(px) + dx}/${Math.floor(py) + dy}`);
        }
      }
      if (out.size >= TRIP_TILES) return [...out].slice(0, TRIP_TILES);
    }
  }
  return [...out];
}

async function trim() {
  const cache = await caches.open(MAP), keys = await cache.keys();
  await Promise.all(keys.slice(0, Math.max(0, keys.length - MAP_ENTRIES)).map((k) => cache.delete(k)));
}

async function keepMap(points) {
  const info = await (await fresh(new Request(`https://${MAP_HOST}/planet`), MAP)).json();
  const template = info.tiles[0], cache = await caches.open(MAP);
  const todo = tilesAlong(points).map((t) => { const [z, x, y] = t.split("/"); return template.replace("{z}", z).replace("{x}", x).replace("{y}", y); });
  const worker = async () => {
    for (let url; (url = todo.shift()); ) {
      if (await cache.match(url)) continue;
      try { const r = await fetch(url); if (r.ok) await cache.put(url, r); } catch { return; } // signal gone: stop
    }
  };
  await Promise.all(Array.from({ length: 4 }, worker));
  await trim();
}

self.addEventListener("message", (event) => {
  if (event.data?.type === "keep-map" && Array.isArray(event.data.points)) event.waitUntil(keepMap(event.data.points).catch(() => {}));
});
