// Cache only the display shell. Events and video configuration always use the network.
const cacheName = `acw-shell-v1:${self.registration.scope}`;
const shellFiles = [
  "index.html", "fullscreen.html", "styles.css", "display-options.js",
  "event-loading.js", "app.js", "fullscreen.js", "slideshow-playlist.mjs"
];
const shellUrls = shellFiles.map((file) => new URL(file, self.registration.scope).href);

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(cacheName)
    .then((cache) => cache.addAll(shellUrls.map((url) => new Request(url, { cache: "reload" }))))
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  const canonical = url.href.split(/[?#]/)[0];
  const key = canonical === self.registration.scope ? shellUrls[0] : canonical;
  if (!shellUrls.includes(key)) return;

  event.respondWith((async () => {
    const cache = await caches.open(cacheName);
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetch(event.request, { signal: controller.signal });
      if (response.ok) {
        try { await cache.put(key, response.clone()); } catch { /* Cache may be full. */ }
      }
      if (response.status >= 500) return (await cache.match(key)) || response;
      return response;
    } catch (error) {
      const saved = await cache.match(key);
      if (saved) return saved;
      throw error;
    } finally {
      clearTimeout(timer);
    }
  })());
});
