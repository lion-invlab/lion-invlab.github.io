// TAC PWA prototype service worker.
// Strategy: network-first for pages (a new morning report must never be
// stuck behind yesterday's cache), cache fallback when offline.
const CACHE = "tac-pwa-demo-v2";
const PRECACHE = ["./", "./index.html", "./history.html", "./install.html",
  "./offline.html", "./manifest.webmanifest", "./icon.svg?v=2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET" || new URL(req.url).origin !== self.location.origin) return;
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(req, copy));
      return res;
    }).catch(async () => {
      const hit = await caches.match(req, { ignoreSearch: true });
      return hit || caches.match("./offline.html");
    }));
    return;
  }
  e.respondWith(caches.match(req, { ignoreSearch: true }).then((hit) => hit || fetch(req).then((res) => {
    const copy = res.clone();
    caches.open(CACHE).then((c) => c.put(req, copy));
    return res;
  })));
});
