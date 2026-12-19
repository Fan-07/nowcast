// Keeps the app's own files so it opens with no signal and installs to the home screen.
// Always asks the network first, so a newer version shows as soon as there is one.
// Weather and maps (anything under /api or on another site) never come from here: old weather
// is worse than none.
const SHELL = "nowcast-shell";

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

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(SHELL).then((cache) => cache.put(event.request, copy));
        }
        return response;
      })
      .catch(() => caches.match(event.request).then((hit) => hit ?? caches.match("./"))),
  );
});
