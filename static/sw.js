"use strict";

const appPath = new URL(self.registration.scope).pathname;
const app = appPath.slice(1);

if (app === "owner" || app === "manager") {
  const cachePrefix = "tuljai-offline-" + app + "-";
  const offlineCache = cachePrefix + "v1";
  const offlinePage = "/offline.html?app=" + app;
  const offlineFiles = [
    offlinePage, "/theme.css", "/offline.css", "/typography.css",
    "/fonts/inter-latin.woff2", "/fonts/inter-latin-ext.woff2", "/icons/" + app + "-192.png",
    ...(app === "manager" ? ["/manager-language.js"] : []),
  ];

  self.addEventListener("install", event => {
    event.waitUntil(caches.open(offlineCache).then(cache => cache.addAll(offlineFiles)).then(() => self.skipWaiting()));
  });

  self.addEventListener("activate", event => {
    event.waitUntil(caches.keys().then(keys => Promise.all(keys
      .filter(key => key.startsWith(cachePrefix) && key !== offlineCache).map(key => caches.delete(key))))
      .then(() => self.clients.claim()));
  });

  self.addEventListener("fetch", event => {
    const {request} = event;
    const url = new URL(request.url);
    if (request.method !== "GET" || url.origin !== self.location.origin) return;

    // Keep only public offline assets. Signed-in pages and API responses always use the network.
    if (request.mode === "navigate" && url.pathname === appPath) {
      event.respondWith(fetch(request).catch(async () => {
        const cache = await caches.open(offlineCache);
        return await cache.match(offlinePage) || Response.error();
      }));
    } else if (offlineFiles.includes(url.pathname + url.search)) {
      event.respondWith(caches.open(offlineCache).then(async cache => await cache.match(request) || fetch(request)));
    }
  });
} else {
  // Retire older installs that used one registration for the whole site.
  self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
  self.addEventListener("activate", event => event.waitUntil(self.registration.unregister()));
}
